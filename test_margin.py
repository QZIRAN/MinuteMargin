"""Offline tests. The fixed model below is for dispatch tests only, never for evidence."""
from dataclasses import replace
from pathlib import Path
from unittest import TestCase
from unittest.mock import patch
import json
import os
import random
import socket
import unittest

from agent import run, STRATEGIES
from audit import inspect_row, load, verify_sources
from fixtures import CASES
from instrument import offline, read_wire, sdk, span, AGENT, DATA
from local_model import Answer, parse
from network import check, rank, oracle, Trip, PRIORITIES, LINKS, PILOT
from run import schedule

ROOT = Path(__file__).parent / "evidence"
ASH = LINKS[0]


class Timetable(TestCase):
    def test_half_open_ride(self):
        t = replace(PILOT[0], outages=(("Ash", 9, 12), ("Ash", 14, 16)))
        a = check(t, ASH)
        self.assertEqual((a.lift_at, a.spare, a.ok), (12, 1, True))

    def test_one_minute_overlap(self):
        self.assertFalse(check(replace(PILOT[0], outages=(("Ash", 13, 14),)), ASH).ok)

    def test_zero_spare_valid(self):
        c = check(PILOT[2], LINKS[2])
        self.assertEqual((c.lift_at, c.spare, c.ok), (20, 0, True))
        self.assertEqual(oracle(PILOT[2]), "Bell")

    def test_chained_repairs_unsorted(self):
        t = replace(PILOT[0], outages=(("Ash", 14, 16), ("Ash", 12, 13)))
        self.assertEqual(check(t, ASH).lift_at, 16)
        self.assertFalse(check(t, ASH).ok)

    def test_inclusive_limits(self):
        self.assertTrue(check(replace(PILOT[0], minutes=8), ASH).ok)
        self.assertEqual(check(replace(PILOT[0], minutes=7), ASH).reason, "budget")
        self.assertEqual(check(replace(PILOT[0], walk=199), ASH).reason, "walk")
        self.assertIsNone(oracle(replace(PILOT[0], walk=49)))

    def test_earlier_breaks_buffer_tie(self):
        t = replace(PILOT[2], outages=(("Cove", 12, 17),))
        self.assertEqual(check(t, LINKS[2]).spare, check(t, LINKS[1]).spare)
        self.assertEqual(oracle(t), "Bell")

    def test_invalid_fixtures(self):
        for a in [dict(minutes=-1), dict(walk=-1), dict(priority="unsafe"),
                  dict(outages=(("Cove", 10, 10),)), dict(outages=(("Real", 12, 13),))]:
            with self.assertRaises(ValueError):
                replace(PILOT[0], **a)

    def test_all_single_intervals(self):
        for route in LINKS:
            for start in range(25):
                for stop in range(start + 1, 26):
                    t = replace(PILOT[0], outages=((route.hub, start, stop),))
                    c = check(t, route)
                    slots = [i for i in range(route.ready, route.departure - 2)
                             if {i, i + 1}.isdisjoint(range(start, stop))]
                    self.assertEqual(c.lift_at if c.ok else None, min(slots, default=None))

    def test_oracle_independent_randomized(self):
        rng = random.Random(320)
        for _ in range(2500):
            closures = tuple((rng.choice(LINKS).hub, a, a + rng.randint(1, 9))
                             for a in rng.choices(range(7, 23), k=rng.randint(0, 10)))
            t = Trip("X", "", rng.choice(PRIORITIES), closures, rng.choice([0, 50, 99, 100, 150, 200]),
                     rng.choice([6, 7, 8, 13, 14]))
            choices = [c for r in LINKS if (c := check(t, r)).ok]
            best = min(choices, key=lambda c: rank(c, t.priority)) if choices else None
            self.assertEqual(oracle(t), best.route.hub if best else None)


class Usage(TestCase):
    log = ("common_perf_print: prompt eval time = 11.0 ms / 18 tokens\n"
           "common_perf_print: eval time = 7.0 ms / 2 runs\n"
           "common_perf_print: total time = 20.2 ms / 20 tokens\n")

    def test_parse_actual_format(self):
        self.assertEqual(parse("Cove [end of text]\r\n", self.log, ["Cove"]),
                         Answer("Cove", 18, 2, 11., 7.))

    def test_fail_closed_on_counter_or_output_error(self):
        for result, log in (("Cove", self.log), ("Real [end of text]", self.log),
                            ("Cove [end of text]", self.log.replace("20 tokens", "21 tokens")),
                            ("Cove [end of text]", "")):
            with self.assertRaises(RuntimeError):
                parse(result, log, ["Cove"])


class Sdk(TestCase):
    @classmethod
    def setUpClass(cls):
        with patch.dict(os.environ, {"SENTRY_DSN": "https://example@never.invalid/2",
                                     "SENTRY_ENVIRONMENT": "DO_NOT_RECORD", "SENTRY_RELEASE": "DO_NOT_RECORD",
                                     "SENTRY_SPOTLIGHT": "http://never.invalid/"}):
            cls.box = offline()

    def test_no_socket_or_integrations(self):
        with self.assertRaises(PermissionError):
            socket.socket()
        client = sdk.get_client()
        self.assertIs(client.transport, self.box)
        self.assertFalse(client.integrations)
        self.assertEqual(DATA, client.options["data_collection"])

    def test_canaries_not_in_wire(self):
        secret = "DO_NOT_RECORD"
        sdk.new_trace()
        with sdk.isolation_scope() as scope:
            scope.set_user({"email": secret})
            scope.set_tag("probe", secret)
            with span("invoke_agent", AGENT) as root:
                for field in ("gen_ai.input.messages", "gen_ai.output.messages",
                              "gen_ai.tool.call.arguments", "gen_ai.tool.call.result",
                              "process.command_args", "gen_ai.request.model", "margin.checked",
                              "margin.strategy", "sentry.environment"):
                    root.set_attribute(field, secret)
        wires = self.box.drain()
        for w in wires:
            self.assertNotIn(secret.encode(), w)
            self.assertNotIn(b"thread.", w)
            self.assertNotIn(b"process.", w)
            read_wire(w)

    def test_envelope_extras_rejected(self):
        row = json.loads((ROOT / "pilot.jsonl").read_text().splitlines()[0])
        wire = row["envelopes"][0].encode()
        for tampered in (wire.replace(b'"sent_at"', b'"host":"red","sent_at"'),
                         wire.replace(b"margin.checked", b"private.secret"),
                         wire.replace(b"MinuteMargin", b"SecretPerson")):
            with self.assertRaises(ValueError):
                read_wire(tampered)

    def test_dispatch_all_fixtures(self):
        # A deterministic test double exercises every harness branch.
        def stub(task, options):
            return Answer(options[0], 42, 1, 2.5, 1.3)
        for t in PILOT + CASES:
            for method in STRATEGIES:
                row = run(stub, t, method)
                row.update(repeat=1, envelopes=[w.decode() for w in self.box.drain()])
                metric = inspect_row(row)
                self.assertEqual(metric["answer"] is None, oracle(t) is None)
                if method != "probe" and metric["options"] <= 1:
                    self.assertEqual(metric["calls"], 0)


class Evidence(TestCase):
    def test_frozen_sources(self):
        verify_sources(ROOT)

    def test_balanced_schedule(self):
        jobs = schedule()
        self.assertEqual(len(jobs), 144)
        self.assertEqual([x[1:] for x in jobs[:72]], [x[1:] for x in reversed(jobs[72:])])
        for method in STRATEGIES:
            for pos in range(3):
                self.assertEqual(sum(m == method for _, _, m in jobs[pos:72:3]), 8)

    def test_captured_pilot(self):
        rows = load(ROOT / "pilot.jsonl", "pilot")
        self.assertEqual(len(rows), 12)
        self.assertEqual([r["answer"] for r in rows if r["case"] == "P03"], ["Cove", "Cove", "Bell"])

    def test_tampered_ledger(self):
        row = json.loads((ROOT / "pilot.jsonl").read_text().splitlines()[0])
        row["selected"] = "Bell"
        with self.assertRaises(ValueError):
            inspect_row(row)


if __name__ == "__main__":
    unittest.main()
