"""Offline llama.cpp completion. Only the closed synthetic fixture set is passed in."""
import hashlib
import os
from pathlib import Path
import re
import subprocess
from dataclasses import dataclass

MODEL = "Qwen2.5-Coder-1.5B-Instruct-Q4_K_M"
WEIGHTS = "cc324af070c2ecbfd324a30884d2f951a7ff756aba85cb811a6ec436933bb046"


@dataclass(frozen=True)
class Answer:
    choice: str
    inputs: int
    outputs: int
    prefill_ms: float
    decode_ms: float


def parse(stdout, log, options):
    # With EOS and no prompt cache, the last sampled stop token isn't decoded.
    # Count the evaluated completion tokens, excluding the stop marker.
    text, stop, tail = stdout.partition("[end of text]")
    if not stop or tail.strip() or text.strip() not in options:
        raise RuntimeError("Incomplete or invalid local tool request")
    def perf(label, unit):
        match = re.search(r"common_perf_print:\s+" + label +
                          r" time =\s*([\d.]+) ms\s*/\s*(\d+) " + unit, log)
        if not match:
            raise RuntimeError("Missing llama.cpp usage counters")
        return float(match[1]), int(match[2])
    pre, n = perf("prompt eval", "tokens")
    dec, m = perf("eval", "runs")
    _, total = perf("total", "tokens")
    if n + m != total or n < 1 or m < 1:
        raise RuntimeError("Inconsistent llama.cpp usage counters")
    return Answer(text.strip(), n, m, pre, dec)


class LocalModel:
    def __init__(self):
        self.exe = Path(os.environ["LIFT_BIN"]).resolve(strict=True)
        self.path = Path(os.environ["LIFT_MODEL"]).resolve(strict=True)
        with self.path.open("rb") as f:
            if hashlib.file_digest(f, "sha256").hexdigest() != WEIGHTS:
                raise RuntimeError("Unexpected model. Check the Q4_K_M file.")

    def __call__(self, task, options):
        if not options or not all(re.fullmatch("[A-Za-z_]+", o) for o in options):
            raise ValueError("Invalid tool grammar")
        grammar = "root ::= " + " | ".join(f'"{o}"' for o in options)
        prompt = ("<|im_start|>system\nYou select one tool argument. Return only its exact value."
                  "<|im_end|>\n<|im_start|>user\n" + task + "<|im_end|>\n<|im_start|>assistant\n")
        args = [str(self.exe), "-m", str(self.path), "--offline", "-t", "1", "-tb", "1",
                "--prio", "-1", "--poll", "0", "-ngl", "0", "-c", "512", "--no-warmup",
                "--no-display-prompt", "--simple-io", "--no-conversation", "--temp", "0",
                "--seed", "7", "-n", "12", "--perf", "--grammar", grammar, "-p", prompt]
        flags = {}
        if os.name == "nt":
            flags["creationflags"] = subprocess.IDLE_PRIORITY_CLASS | subprocess.CREATE_NO_WINDOW
        result = subprocess.run(args, capture_output=True, timeout=90,
                                env={k: v for k, v in os.environ.items() if k.upper() in
                                     ("SYSTEMROOT", "WINDIR", "TEMP", "TMP")}, **flags)
        if result.returncode:
            raise RuntimeError("llama-completion failed. Check the build and local model.")
        return parse(result.stdout.decode(), result.stderr.decode(errors="replace"), options)
