"""Prospective follow-up. No edits to the frozen model, prompts or benchmark."""
from collections import Counter
from dataclasses import replace
from datetime import datetime, timezone
from hashlib import sha256
from pathlib import Path
from random import Random
import argparse
import json

from agent import run
from audit import inspect_row, verify_sources, verify
from fixtures import CASES
from instrument import offline
from local_model import LocalModel, WEIGHTS
from network import PILOT, PRIORITIES, Trip, oracle
from run import ALL

SEED = 32122026
HERE = Path(__file__).resolve().parent
EVIDENCE = HERE / "evidence"
# Each block specifies the walk limit, lift outages, and three original sentences.
# Label order follows PRIORITIES. The seed shuffles execution, not phrasing.
BLOCKS = (
    (200, (("Cove", 12, 14),), (
        "My only goal is to set foot on the pier before the other trains get there.",
        "Please cut the distance between platforms to a minimum.",
        "Which transfer gives me the biggest cushion before the train leaves?")),
    (200, (("Ash", 12, 15),), (
        "Choose the lowest arrival time on the clock.",
        "I want to cover the fewest meters while changing trains.",
        "Give me the longest gap between finishing the transfer and departure.")),
    (200, (("Bell", 11, 15),), (
        "I have an appointment at the pier. Pick whichever gets there first.",
        "I am carrying a suitcase, so keep the route on foot as short as you can.",
        "I'm nervous about missing the connection. Give me the most time in reserve.")),
    (200, (("Cove", 13, 21), ("Bell", 12, 14)), (
        "I care more about getting there early than how far I have to walk.",
        "A later arrival is fine if it saves me the most steps.",
        "An early arrival matters less to me than having plenty of time to board.")),
    (200, (("Dune", 15, 19),), (
        "Sort by time of arrival at Pier and take the first one.",
        "Rank the options by walking distance, smallest first.",
        "Select the connection with the greatest number of spare minutes.")),
    (150, (("Cove", 13, 16),), (
        "Which train puts me at my destination in the least time?",
        "Where would I have the shortest trek to the connecting train?",
        "Which stop gives me the most leeway if I am slow to board?")),
)


def plan():
    old = {t.request.casefold() for t in PILOT + CASES}
    cases = []
    for i, (limit, outages, sentences) in enumerate(BLOCKS, 1):
        group = [Trip(f"G{i:02}{j}", s, p, outages, limit, 14)
                 for j, (s, p) in enumerate(zip(sentences, PRIORITIES, strict=True))]
        targets = {oracle(t) for t in group}
        verify(len(targets) == 3 and None not in targets, "priorities must not share a hub")
        cases.extend(group)
    phrases = {t.request.casefold() for t in cases}
    verify(not old & phrases and len(phrases) == len(cases) == 18, "repeated sentence")
    verify(Counter(t.priority for t in cases) == {p: 6 for p in PRIORITIES}, "unbalanced")
    Random(SEED).shuffle(cases)
    return cases


def digest(path):
    return sha256(path.read_bytes().replace(b"\r\n", b"\n")).hexdigest()


def manifest():
    verify_sources(EVIDENCE)
    return dict(seed=SEED, strategy="policy", model_sha256=WEIGHTS,
                script_sha256=digest(Path(__file__)), frozen_sources_sha256=digest(EVIDENCE / "source.sha256"),
                benchmark_sha256=digest(EVIDENCE / "benchmark.jsonl"),
                plan=[dict(id=t.key, preference=t.priority, request=t.request, expected=oracle(t),
                           walk=t.walk, budget=t.minutes, outages=list(map(list, t.outages))) for t in plan()])


def freeze(folder):
    folder.mkdir(exist_ok=False)
    meta = manifest()
    meta["frozen_utc"] = datetime.now(timezone.utc).isoformat()
    with (folder / "plan.json").open("x", encoding="utf8", newline="\n") as f:
        print(json.dumps(meta, indent=2), file=f)
    print(meta["frozen_utc"], meta["script_sha256"])


def frozen(folder):
    saved = json.loads((folder / "plan.json").read_text(encoding="utf8"))
    stamp = datetime.fromisoformat(saved.pop("frozen_utc"))
    verify(saved == manifest(), "follow-up plan or main data changed")
    return stamp


def execute(folder):
    frozen(folder)
    box = offline()
    model = LocalModel()
    with (folder / "runs.jsonl").open("x", encoding="utf8", newline="\n") as f:
        for t in plan():
            row = run(model, t, "policy")
            row.update(repeat=1, envelopes=[w.decode() for w in box.drain()])
            print(json.dumps(row, separators=(",", ":")), file=f, flush=True)
            print(t.key, row["arguments"], row["selected"], flush=True)


def evaluate(folder):
    stamp = frozen(folder)
    data = [json.loads(line) for line in (folder / "runs.jsonl").read_text(encoding="utf8").splitlines()]
    seen = set()
    results = []
    for t, raw in zip(plan(), data, strict=True):
        verify(raw["case"] == t.key and raw["strategy"] == "policy" and raw["repeat"] == 1, "wrong order")
        # Allow the existing auditor to look up a fresh fixture only for this call.
        verify(t.key not in ALL, "case key conflict")
        ALL[t.key] = t
        try:
            r = inspect_row(raw)
        finally:
            del ALL[t.key]
        verify(r["trace"] not in seen and r["calls"] == 1, "unexpected run")
        seen.add(r["trace"])
        start = json.loads(raw["envelopes"][0].splitlines()[2])["items"][-1]["start_timestamp"]
        verify(start > stamp.timestamp(), "run predates freeze")
        guessed = r["arguments"][0]
        verify(r["answer"] == oracle(replace(t, priority=guessed)), "tool dispatch mismatch")
        results.append(dict(id=t.key, request=t.request, expected=t.priority, inferred=guessed,
                            target=r["optimal"], selected=r["answer"], intent_ok=guessed == t.priority,
                            route_ok=r["correct"], tokens=r["tokens"], ms=r["ms"], trace=r["trace"]))
    return results


def summary(rows):
    return dict(unique=len(rows), correct_intent=sum(r["intent_ok"] for r in rows),
                correct_route=sum(r["route_ok"] for r in rows),
                lucky=sum(r["route_ok"] and not r["intent_ok"] for r in rows),
                by_preference={p: sum(r["intent_ok"] and r["expected"] == p for r in rows)
                               for p in PRIORITIES},
                errors=[r for r in rows if not r["intent_ok"]])


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=["freeze", "run", "audit"])
    parser.add_argument("folder", nargs="?", type=Path, default=EVIDENCE / "generalization")
    opts = parser.parse_args()
    if opts.action == "freeze":
        freeze(opts.folder)
    else:
        if opts.action == "run":
            execute(opts.folder)
        print(json.dumps(summary(evaluate(opts.folder)), indent=2))
