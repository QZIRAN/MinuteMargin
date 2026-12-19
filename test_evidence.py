"""Checks on the preserved runs, without model inference or any network use."""
import json
import unittest
from collections import Counter
from hashlib import sha256
from pathlib import Path

from audit import load, report, inspect_row, read_wire
from generalize import evaluate, plan, summary
from network import LINKS, PRIORITIES, oracle, check, rank
from dataclasses import replace

BASE = Path(__file__).parent
DIR = BASE / "evidence"


class Archive(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.rows = load(DIR / "benchmark.jsonl")
        cls.metrics = report(cls.rows)
        cls.follow = evaluate(DIR / "generalization")

    def test_main_capture_unchanged(self):
        main = DIR / "benchmark.jsonl"
        self.assertEqual(sha256(main.read_bytes().replace(b"\r\n", b"\n")).hexdigest(),
                         "dae51ae577bc07bf17d4b4510a57664c3ffe56749f39f5d9510c795e589b408b")
        self.assertEqual(sum(r["spans"] for r in self.rows), 580)
        self.assertEqual(self.metrics["changed_arguments"], [])

    def test_denominators(self):
        for key in ("first", "second"):
            for method, tokens, best in (("probe", 4021, 12), ("join", 2296, 13), ("policy", 1207, 22)):
                single = self.metrics[key][method]
                both = self.metrics["all"][method]
                self.assertEqual((single["runs"], single["tokens"], single["matches"]), (24, tokens, best))
                self.assertEqual((both["runs"], both["tokens"], both["matches"]), (48, tokens * 2, best * 2))

    def test_right_route_wrong_intent(self):
        for n in [1, 2]:
            model = [r for r in self.rows if r["repeat"] == n and r["method"] == "policy" and r["calls"]]
            self.assertEqual(len(model), 18)
            wrong = [r for r in model if r["arguments"] != [r["priority"]]]
            self.assertEqual(len(wrong), 4)
            self.assertEqual({r["case"] for r in wrong if r["correct"]}, {"T041", "T051"})

    def test_distinct_targets_and_no_ties(self):
        for t in plan():
            eligible = [c for r in LINKS if (c := check(t, r)).ok]
            targets = []
            for p in PRIORITIES:
                target = oracle(replace(t, priority=p))
                costs = [rank(c, p)[0] for c in eligible]
                self.assertEqual(costs.count(min(costs)), 1)
                targets.append(target)
            self.assertEqual(len(set(targets)), 3)

    def test_followup(self):
        s = summary(self.follow)
        self.assertEqual((s["correct_route"], s["correct_intent"], s["lucky"]), (14, 14, 0))
        self.assertEqual(s["by_preference"], {"arrival": 6, "walking": 2, "buffer": 6})
        self.assertEqual(sum(r["tokens"] for r in self.follow), 1280)
        self.assertEqual({r["id"] for r in s["errors"]}, {"G011", "G021", "G041", "G061"})

    def test_film_is_distinct(self):
        film = load(DIR / "film.jsonl", "film")
        pilot = load(DIR / "pilot.jsonl", "pilot")
        self.assertEqual([(r["case"], r["method"], r["answer"]) for r in film],
                         [("P03", "probe", "Cove"), ("P03", "join", "Cove"),
                          ("P03", "policy", "Bell"), ("T070", "policy", None)])
        runs = self.rows + film + pilot + self.follow
        self.assertEqual(len({r["trace"] for r in runs}), len(runs))

    def test_wire_fields_and_totals(self):
        types = Counter()
        for path in DIR.rglob("*.jsonl"):
            for line in path.read_text(encoding="utf8").splitlines():
                for wire in json.loads(line)["envelopes"]:
                    for s in read_wire(wire.encode()):
                        types[s["attributes"]["gen_ai.operation.name"]["value"]] += 1
                        for forbidden in ("command_args", "process.", "thread.", "user.", "host.",
                                          "tool.call.arguments", "tool.call.result", "environment",
                                          "input.messages", "output.messages", "stacktrace"):
                            self.assertNotIn(forbidden, wire)
        self.assertEqual(types["invoke_agent"], 178)
        self.assertEqual(types["chat"], 165)
        self.assertEqual(types["execute_tool"], 302 + 23 + 7 + 36)

    def test_tampered_tokens(self):
        row = json.loads((DIR / "pilot.jsonl").read_text().splitlines()[0])
        head, item, payload = row["envelopes"][0].splitlines()
        body = json.loads(payload)
        chat = next(s for s in body["items"] if s["name"].startswith("chat "))
        chat["attributes"]["gen_ai.usage.total_tokens"]["value"] += 1
        body_text = json.dumps(body, separators=(",", ":"))
        item = json.loads(item)
        item["length"] = len(body_text.encode())
        row["envelopes"][0] = head + "\n" + json.dumps(item) + "\n" + body_text + "\n"
        with self.assertRaisesRegex(ValueError, "inconsistent token"):
            inspect_row(row)


if __name__ == "__main__":
    unittest.main()
