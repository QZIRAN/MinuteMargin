"""Optional independent token audit. No inference, sockets, server or trace submission."""
from functools import cache
from pathlib import Path
import hashlib
import json
import os
import subprocess

from audit import read_wire, attributes, verify, verify_sources
from generalize import plan, evaluate
from local_model import WEIGHTS
from network import LINKS, check
from run import ALL

DIR = Path(__file__).parent / "evidence"


@cache
def tokens(text):
    flags = {}
    if os.name == "nt":
        flags["creationflags"] = subprocess.IDLE_PRIORITY_CLASS | subprocess.CREATE_NO_WINDOW
    cmd = [os.environ["LIFT_TOKENIZER"], "-m", os.environ["LIFT_MODEL"], "--offline",
           "-t", "1", "--prio", "-1", "--ids", "-p", text]
    proc = subprocess.run(cmd, capture_output=True, timeout=30,
                          env={k: v for k, v in os.environ.items() if k.upper() in
                               ("SYSTEMROOT", "WINDIR", "TEMP", "TMP")}, **flags)
    if proc.returncode:
        raise RuntimeError("Check the local llama-tokenize build")
    ids = json.loads(proc.stdout)
    verify(isinstance(ids, list) and all(type(i) is int for i in ids), "bad tokenizer response")
    return len(ids)


def reconstruct(trip, row):
    # Duplicate the frozen request format independently. No original prompt is in the SDK.
    pool = [check(trip, route, live=row["strategy"] != "probe") for route in LINKS]
    menu = [c for c in pool if c.ok]
    for argument in row["arguments"]:
        if row["strategy"] == "policy":
            task = ("Which priority should find_transfer use?\n"
                    "arrival = reach the destination earliest\n"
                    "walking = shortest walk\n"
                    "buffer = most spare time to board\n"
                    f"Rider: {trip.request}\nPriority:")
        else:
            lines = ["Choose the best transfer for this rider. For ties prefer earlier arrival.",
                     "Hub | arrival | walk (m) | spare minutes before boarding"]
            for c in menu:
                r = c.route
                lines.append(f"{r.hub} | 08:{r.finish:02} | {r.metres} | {c.spare}")
            lines.extend(["Rider: " + trip.request, "Give the hub name for the transfer tool."])
            task = "\n".join(lines)
            menu = [c for c in menu if c.route.hub != argument]
        prompt = ("<|im_start|>system\nYou select one tool argument. Return only its exact value."
                  "<|im_end|>\n<|im_start|>user\n" + task + "<|im_end|>\n<|im_start|>assistant\n")
        yield prompt, argument


def main():
    verify_sources(DIR)
    evaluate(DIR / "generalization")
    with open(os.environ["LIFT_MODEL"], "rb") as model:
        verify(hashlib.file_digest(model, "sha256").hexdigest() == WEIGHTS, "unexpected model")
    cases = {**ALL, **{t.key: t for t in plan()}}
    mismatches = []
    for file in sorted(DIR.rglob("*.jsonl")):
        chats = inputs = outputs = 0
        for line in file.read_text(encoding="utf8").splitlines():
            row = json.loads(line)
            t = cases[row["case"]]
            spans = [attributes(s) for w in row["envelopes"] for s in read_wire(w.encode())
                     if s["name"].startswith("chat ")]
            for s, (prompt, argument) in zip(spans, reconstruct(t, row), strict=True):
                counts = tokens(prompt), tokens(argument)
                logged = (s["gen_ai.usage.input_tokens"], s["gen_ai.usage.output_tokens"])
                if counts != logged:
                    mismatches.append((file.name, t.key, row["strategy"], counts, logged))
                chats += 1
                inputs += counts[0]
                outputs += counts[1]
        print(file.name, chats, "chats,", inputs, "input,", outputs, "output", flush=True)
    print(tokens.cache_info().misses, "distinct strings checked")
    print(len(mismatches), "mismatches", mismatches[:10])
    verify(not mismatches, "check tokenizer and counter definitions")


if __name__ == "__main__":
    main()
