"""Run fixed cases in an offline CLI. No external user input or server mode."""
import argparse
import itertools
import json
from pathlib import Path
from random import Random

from agent import run, STRATEGIES
from fixtures import CASES
from instrument import offline, read_wire
from local_model import LocalModel
from network import PILOT, LINKS, LIFT, oracle

ALL = {t.key: t for t in PILOT + CASES}


def schedule():
    # Permute the block order. Each of the six possible method orders occurs
    # four times in the first pass. Reverse both orders for a second pass.
    orders = list(itertools.permutations(STRATEGIES))
    grid = list(CASES)
    Random(320).shuffle(grid)
    first = [(t, method) for i, t in enumerate(grid) for method in orders[i % len(orders)]]
    return [(1, *pair) for pair in first] + [(2, *pair) for pair in reversed(first)]


def clock(m):
    return f"{8 + m // 60:02}:{m % 60:02}"


def explain(trip, row):
    print(f"SYNTHETIC  /  Salt to Pier  /  {trip.key}  /  {row['strategy']}")
    print(f"{trip.request}   Limits: {trip.walk} m, {trip.minutes} min.")
    print("Model arguments:", ", ".join(row["arguments"]) or "(no choice needed)")
    for c in row["checks"]:
        r = next(r for r in LINKS if r.hub == c["hub"])
        reasons = {"walk": f"{r.metres} m exceeds limit",
                   "budget": f"{r.budget} min exceeds budget",
                   "miss": f"next lift {clock(c['lift_at'])} leaves too little time for {clock(r.departure)}",
                   "open": f"feasible, {c['spare']} min spare"}
        print(f"  {r.hub:5}   {reasons[c['reason']]}")
        if row["selected"] == r.hub:
            line = (f"Via {r.hub}. Arrive {clock(r.inbound)}, walk {r.metres} m. "
                    f"Lift {clock(c['lift_at'])}-{clock(c['lift_at'] + LIFT)}, "
                    f"depart {clock(r.departure)}, reach Pier {clock(r.finish)}.")
    print(line if row["selected"] else "No feasible transfer within these limits.")
    print("Reference optimum:", oracle(trip) or "none")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--case", choices=ALL, default="P03")
    parser.add_argument("--strategy", choices=STRATEGIES, default="policy")
    parser.add_argument("--suite", choices=["pilot", "benchmark"])
    parser.add_argument("--save", type=Path, help="New JSONL file only. Existing files are protected.")
    args = parser.parse_args()
    box = offline()
    model = LocalModel()
    jobs = [(1, ALL[args.case], args.strategy)]
    if args.suite == "pilot":
        jobs = [(1, t, method) for t in PILOT for method in STRATEGIES]
    if args.suite == "benchmark":
        jobs = schedule()
    if args.save:
        args.save.touch(exist_ok=False)
    for i, (rep, t, method) in enumerate(jobs, 1):
        row = run(model, t, method)
        wires = box.drain()
        row.update(repeat=rep, envelopes=[w.decode("utf-8") for w in wires])
        spans = [s for w in wires for s in read_wire(w)]
        root, = [s for s in spans if s["is_segment"]]
        usage = sum(s["attributes"].get("gen_ai.usage.total_tokens", {}).get("value", 0) for s in spans)
        if args.save:
            with args.save.open("a", encoding="utf-8", newline="\n") as f:
                print(json.dumps(row, separators=(",", ":")), file=f)
        if not args.suite:
            explain(t, row)
        elapsed = root["end_timestamp"] - root["start_timestamp"]
        print(f"{i}/{len(jobs)} {t.key} {method:6} result={row['selected']} "
              f"target={oracle(t)} {elapsed:.3f}s {usage} tokens | "
              f"{len(spans)} offline SDK spans | {root['trace_id'][:8]}", flush=True)


if __name__ == "__main__":
    main()
