"""Synthetic tool-use harness. Never gives the scoring label to the model."""
from instrument import sdk, span, AGENT
from local_model import MODEL
from network import LINKS, PRIORITIES, check, rank


def chat(model, task, options, turn, actions):
    with span("chat", MODEL, round=turn) as s:
        answer = model(task, options)
        if answer.choice not in options:
            raise ValueError("Unrecognized argument")
        s.set_attribute("gen_ai.response.model", MODEL)
        for key, count in (("input", answer.inputs), ("output", answer.outputs),
                           ("total", answer.inputs + answer.outputs)):
            s.set_attribute(f"gen_ai.usage.{key}_tokens", count)
        s.set_attribute("margin.prefill_ms", answer.prefill_ms)
        s.set_attribute("margin.decode_ms", answer.decode_ms)
    actions.append(answer.choice)
    return answer.choice


def choose(model, trip, menu, actions):
    if len(menu) == 1:
        return menu[0]
    table = "\n".join(f"{c.route.hub} | 08:{c.route.finish:02} | {c.route.metres} | {c.spare}"
                      for c in menu)
    task = ("Choose the best transfer for this rider. For ties prefer earlier arrival.\n"
            "Hub | arrival | walk (m) | spare minutes before boarding\n" + table +
            "\nRider: " + trip.request + "\nGive the hub name for the transfer tool.")
    hubs = {c.route.hub: c for c in menu}
    return hubs[chat(model, task, tuple(hubs), len(actions) + 1, actions)]


def probe(model, trip, actions):
    with span("execute_tool", "list_transfers") as s:
        nominal = [check(trip, r, live=False) for r in LINKS]
        menu = [c for c in nominal if c.ok]
        s.set_attribute("margin.candidates", len(menu))
    checks = [c for c in nominal if not c.ok]
    while menu:
        pick = choose(model, trip, menu, actions)
        with span("execute_tool", "inspect_lift", candidates=len(menu)) as s:
            actual = check(trip, pick.route)
            checks.append(actual)
            delay = actual.lift_at - pick.route.ready
            s.set_attribute("margin.outcome", "wait" if actual.ok and delay else actual.reason)
            s.set_attribute("margin.wait_min", delay)
        if actual.ok:
            return actual, checks
        menu.remove(pick)
    return None, checks


def joined(model, trip, actions, *, policy=False):
    with span("execute_tool", "join_outages") as s:
        checks = [check(trip, r) for r in LINKS]
        menu = [c for c in checks if c.ok]
        s.set_attribute("margin.candidates", len(menu))
        s.set_attribute("margin.checked", len(checks))
    if not menu:
        return None, checks
    if policy and len(menu) > 1:
        task = ("Which priority should find_transfer use?\n"
                "arrival = reach the destination earliest\n"
                "walking = shortest walk\n"
                "buffer = most spare time to board\n"
                f"Rider: {trip.request}\nPriority:")
        priority = chat(model, task, PRIORITIES, 1, actions)
        with span("execute_tool", "find_transfer", candidates=len(menu)) as s:
            pick = min(menu, key=lambda c: rank(c, priority))
            s.set_attribute("margin.wait_min", pick.lift_at - pick.route.ready)
    else:
        pick = choose(model, trip, menu, actions)
        with span("execute_tool", "verify_transfer", candidates=len(menu)) as s:
            pick = check(trip, pick.route)
            s.set_attribute("margin.wait_min", pick.lift_at - pick.route.ready)
    return pick, checks


def policy(model, trip, actions):
    return joined(model, trip, actions, policy=True)


STRATEGIES = {"probe": probe, "join": joined, "policy": policy}


def run(model, trip, strategy):
    sdk.new_trace()
    actions = []
    with span("invoke_agent", AGENT, strategy=strategy) as parent:
        selected, checks = STRATEGIES[strategy](model, trip, actions)
        parent.set_attribute("margin.outcome", "found" if selected else "none")
        parent.set_attribute("margin.checked", len(checks))
    return dict(case=trip.key, strategy=strategy, arguments=actions,
                selected=selected.route.hub if selected else None, checks=[c.record() for c in checks])
