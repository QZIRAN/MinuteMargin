"""Recompute results from actual SDK envelopes and the synthetic decision ledger."""
import argparse
import hashlib
import json
import math
from pathlib import Path
from statistics import median

from agent import STRATEGIES
from instrument import AGENT, read_wire
from local_model import MODEL
from network import LINKS, PILOT, PRIORITIES, check, oracle, rank
from run import ALL, schedule


def verify(ok, detail):
    if not ok:
        raise ValueError(detail)


def attributes(span):
    return {k: o["value"] for k, o in span["attributes"].items()}


def duration(span):
    return (span["end_timestamp"] - span["start_timestamp"]) * 1000


def expected(trip, method, arguments):
    """Replay only tool dispatch, without calling the model or the traced harness."""
    events = []
    args = iter(arguments)

    def request(options):
        arg = next(args, None)
        verify(arg in options, "missing or impossible tool argument")
        events.append(("chat", MODEL, {}))
        return arg

    def tool(name, **data):
        events.append(("execute_tool", name, {"margin." + k: v for k, v in data.items()}))

    chosen = None
    if method == "probe":
        pool = [check(trip, r, live=False) for r in LINKS]
        available = {c.route.hub: c.route for c in pool if c.ok}
        tool("list_transfers", candidates=len(available))
        checks = [c for c in pool if not c.ok]
        while available:
            hub = request(available) if len(available) > 1 else next(iter(available))
            result = check(trip, available[hub])
            checks.append(result)
            delay = result.lift_at - result.route.ready
            tool("inspect_lift", candidates=len(available), wait_min=delay,
                 outcome="wait" if result.ok and delay else result.reason)
            if result.ok:
                chosen = result
                break
            del available[hub]
    else:
        checks = [check(trip, r) for r in LINKS]
        available = {c.route.hub: c for c in checks if c.ok}
        n = len(available)
        tool("join_outages", candidates=n, checked=len(checks))
        if n:
            if method == "policy" and n > 1:
                intent = request(PRIORITIES)
                chosen = min(available.values(), key=lambda c: rank(c, intent))
                name = "find_transfer"
            else:
                chosen = available[request(available)] if n > 1 else next(iter(available.values()))
                name = "verify_transfer"
            tool(name, candidates=n, wait_min=chosen.lift_at - chosen.route.ready)
    verify(next(args, None) is None, "unused model argument")
    return events, checks, chosen


def inspect_row(row):
    verify(set(row) == {"case", "repeat", "strategy", "selected", "arguments", "checks", "envelopes"},
           "unexpected ledger fields")
    t, method = ALL[row["case"]], row["strategy"]
    verify(method in STRATEGIES and row["repeat"] in (1, 2), "bad strategy or repetition")
    events, checks, chosen = expected(t, method, row["arguments"])
    verify(row["checks"] == [c.record() for c in checks], "tool ledger mismatch")
    verify(row["selected"] == (chosen.route.hub if chosen else None), "selection mismatch")
    spans = [s for wire in row["envelopes"] for s in read_wire(wire.encode("utf8"))]
    roots = [s for s in spans if s["is_segment"]]
    verify(len(roots) == 1 and len(spans) == len(events) + 1, "unexpected trace shape")
    root = roots[0]
    verify(len(set(s["span_id"] for s in spans)) == len(spans), "span ID collision")
    verify(root["name"] == "invoke_agent " + AGENT and attributes(root) == {
        "gen_ai.agent.name": AGENT, "sentry.op": "gen_ai.invoke_agent",
        "gen_ai.operation.name": "invoke_agent", "margin.strategy": method,
        "margin.checked": len(checks), "margin.outcome": "found" if chosen else "none"},
        "invalid root")
    inputs = outputs = calls = retries = 0
    model_ms = prefill = decode = 0.
    children = [s for s in spans if not s["is_segment"]]
    for s, (op, name, data) in zip(children, events, strict=True):
        verify(s["trace_id"] == root["trace_id"] and s["parent_span_id"] == root["span_id"],
               "detached span")
        # Windows clock readings can differ by a scheduler tick from monotonic durations.
        verify(s["start_timestamp"] >= root["start_timestamp"] - .02 and
               s["end_timestamp"] <= root["end_timestamp"] + .02, "span outside run")
        a = attributes(s)
        verify(s["name"] == f"{op} {name}" and a["gen_ai.agent.name"] == AGENT and
               a["gen_ai.operation.name"] == op and a["sentry.op"] == "gen_ai." + op,
               "incorrect operation")
        if op == "chat":
            calls += 1
            verify(a["gen_ai.provider.name"] == "llama.cpp" and
                   a["gen_ai.request.model"] == a["gen_ai.response.model"] == MODEL and
                   a["margin.round"] == calls, "invalid model metadata")
            i, o, total = (a[f"gen_ai.usage.{k}_tokens"] for k in ("input", "output", "total"))
            verify(i > 0 and o > 0 and i + o == total, "inconsistent token counters")
            inputs += i
            outputs += o
            retries += total if calls > 1 else 0
            model_ms += duration(s)
            prefill += a["margin.prefill_ms"]
            decode += a["margin.decode_ms"]
        else:
            verify(a["gen_ai.tool.name"] == name and
                   {k: v for k, v in a.items() if k.startswith("margin.")} == data,
                   "invalid tool result")
    verify(len(row["arguments"]) == calls, "missing chat span")
    best = oracle(t)
    feasible = [c for r in LINKS if (c := check(t, r)).ok]
    verify((best is None) == (chosen is None) and (chosen is None or chosen in feasible),
           "invalid feasibility claim")
    regret = None
    if chosen:
        goal = next(c for c in feasible if c.route.hub == best)
        regret = rank(chosen, t.priority)[0] - rank(goal, t.priority)[0]
    return dict(case=t.key, method=method, repeat=row["repeat"], answer=row["selected"],
                optimal=best, correct=row["selected"] == best, priority=t.priority,
                arguments=row["arguments"], regret=regret, options=len(feasible),
                trace=root["trace_id"], spans=len(spans), tools=len(children) - calls,
                calls=calls, inputs=inputs, outputs=outputs, tokens=inputs + outputs,
                retry_tokens=retries, ms=round(duration(root), 3), model_ms=round(model_ms, 3),
                prefill_ms=round(prefill, 2), decode_ms=round(decode, 2))


def load(path, suite="benchmark"):
    rows = [inspect_row(json.loads(line)) for line in Path(path).read_text(encoding="utf8").splitlines()]
    verify(len({r["trace"] for r in rows}) == len(rows), "reused trace")
    ids = [(r["repeat"], r["case"], r["method"]) for r in rows]
    if suite == "benchmark":
        verify(ids == [(rep, t.key, m) for rep, t, m in schedule()], "wrong order or missing runs")
    elif suite == "pilot":
        verify(sorted(ids) == sorted((1, t.key, m) for t in PILOT for m in STRATEGIES),
               "incomplete pilot")
    return rows


def summarize(rows):
    out = {}
    for method in STRATEGIES:
        run = [r for r in rows if r["method"] == method]
        if not run:
            continue
        times = sorted(r["ms"] for r in run)
        totals = {k: round(sum(r[k] for r in run), 3) for k in
                  ("inputs", "outputs", "tokens", "calls", "tools", "spans", "retry_tokens",
                   "model_ms", "prefill_ms", "decode_ms", "ms")}
        out[method] = dict(runs=len(run), matches=sum(r["correct"] for r in run),
                           p50_ms=round(median(times), 3), p95_ms=times[math.ceil(len(times)*.95)-1],
                           **totals)
    return out


def report(rows):
    by_pass = [{(r["case"], r["method"]): r for r in rows if r["repeat"] == n} for n in (1, 2)]
    flips = [(c, m) for (c, m), r in by_pass[0].items()
             if r["arguments"] != by_pass[1][(c, m)]["arguments"]]
    return dict(all=summarize(rows), multiple=summarize([r for r in rows if r["options"] > 1]),
                first=summarize(list(by_pass[0].values())), second=summarize(list(by_pass[1].values())),
                changed_arguments=flips)


def verify_sources(folder):
    for line in (folder / "source.sha256").read_text(encoding="ascii").splitlines():
        value, name = line.split()
        verify(name in {"agent.py", "network.py", "run.py", "fixtures.py", "local_model.py",
                        "instrument.py"}, "unexpected source")
        raw = Path(__file__).with_name(name).read_bytes()
        verify(hashlib.sha256(raw.replace(b"\r\n", b"\n")).hexdigest() == value.lower(),
               f"source differs: {name}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("file", nargs="?", type=Path, default=Path("evidence/benchmark.jsonl"))
    parser.add_argument("--pilot", action="store_true")
    args = parser.parse_args()
    verify_sources(Path(__file__).parent / "evidence")
    data = load(args.file, "pilot" if args.pilot else "benchmark")
    print(json.dumps(summarize(data) if args.pilot else report(data), indent=2))
