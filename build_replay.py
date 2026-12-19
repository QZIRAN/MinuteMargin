"""Produce one self-contained local replay with audited data and no remote assets."""
from dataclasses import asdict
from pathlib import Path
import json

from audit import inspect_row, load, report, verify_sources, attributes, duration
from fixtures import GRID
from generalize import evaluate, plan
from instrument import read_wire
from network import PILOT, LINKS, check, rank, PRIORITIES
from run import ALL

BASE = Path(__file__).parent
DIR = BASE / "evidence"


def replay_row(row):
    metric = inspect_row(row)
    spans = [s for w in row["envelopes"] for s in read_wire(w.encode())]
    root, = [s for s in spans if s["is_segment"]]
    metric["root"] = dict(name=root["name"], id=root["span_id"], attrs=attributes(root))
    children = [s for s in spans if not s["is_segment"]]
    metric["steps"] = [dict(name=s["name"], ms=round(duration(s), 3),
                            attrs=attributes(s), id=s["span_id"], parent=s["parent_span_id"],
                            status=s["status"]) for s in children]
    return metric


def case(t):
    options = [check(t, r) for r in LINKS]
    feasible = [c for c in options if c.ok]
    override = {p: min(feasible, key=lambda c: rank(c, p)).route.hub if feasible else None
                for p in PRIORITIES}
    label = "pilot" if t in PILOT else ("follow-up" if t.key.startswith("G") else GRID[int(t.key[1:3]) - 1][0])
    return dict(**asdict(t), label=label,
                routes=[dict(**asdict(c.route), ready=c.route.ready, **{k: v for k, v in
                        c.record().items() if k != "hub"}) for c in options], override=override)


def build():
    verify_sources(DIR)
    data = {}
    for suite in ("pilot", "benchmark"):
        path = DIR / (suite + ".jsonl")
        rows = load(path, suite)
        if suite == "benchmark":
            data["summary"] = report(rows)
        for line in path.read_text(encoding="utf8").splitlines():
            row = json.loads(line)
            key = row["case"] + "/" + str(row["repeat"])
            if key not in data:
                data[key] = case(ALL[row["case"]])
            data[key][row["strategy"]] = replay_row(row)
    folder = DIR / "generalization"
    data["followup"] = evaluate(folder)
    raw = (folder / "runs.jsonl").read_text(encoding="utf8").splitlines()
    for fixture, line in zip(plan(), raw, strict=True):
        ALL[fixture.key] = fixture
        try:
            entry = case(fixture)
            entry["policy"] = replay_row(json.loads(line))
            data[fixture.key + "/1"] = entry
        finally:
            del ALL[fixture.key]
    html = (BASE / "replay.template").read_text(encoding="utf8")
    blob = json.dumps(data, separators=(",", ":")).replace("<", "\\u003c")
    (BASE / "Replay.html").write_text(html.replace("/*DATA*/", blob), encoding="utf8", newline="\n")


if __name__ == "__main__":
    build()
