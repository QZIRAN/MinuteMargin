# Minute Margin

A local small-model experiment in choosing a step-free connection. **Fictional network only. Do not use it for travel.** The agent sees a closed set of authored requests. There are no maps, live lift feeds, personal trips or booking capabilities.

## Inspect without installing anything

Open **Replay.html** in a browser. The file contains no external assets or network calls. Choose **Lost buffer**, then switch between Probe, Join and Policy. The chart shows the actual closure-adjusted timetable for comparison, including hubs the original agent never inspected. The recorded spans on the right show which work the agent actually did. Expand the details to inspect trace IDs and allowlisted attributes.

Select **Wrong intent** and press **Least walking**. The preview recalculates the choice using the synthetic timetable. The recorded decision and scores never change. The last section links to all four missed requests from a separate generalization check. No sign-in is required.

The companion video is a captioned recording of the real command-line program. A custom display presents stdout, intercepted SDK timings and explanatory cards. These are separate runs from those in the replay. No Sentry dashboard is simulated. The project has **never sent traces to Sentry**. Hosted verification and authentic Sentry screenshots are outstanding.

## What runs

Salt → one transfer at Ash, Bell, Cove or Dune → Pier. Time is measured in whole minutes from 08:00. The inbound and outbound trains are fixed. The budget covers the entire scheduled time from arrival at the hub to departure. The walk limit and time budget are inclusive.

| Hub | Inbound | Walk | Earliest lift | Departure | Pier | Nominal spare |
| --- | --- | ---: | --- | --- | --- | ---: |
| Ash | 08:08 | 200 m | 08:12 | 08:16 | 08:25 | 1 min |
| Bell | 08:10 | 50 m | 08:11 | 08:17 | 08:34 | 3 min |
| Cove | 08:09 | 150 m | 08:12 | 08:23 | 08:36 | 8 min |
| Dune | 08:13 | 100 m | 08:15 | 08:20 | 08:30 | 2 min |

The experiment assumes 50 metres per minute, two uninterrupted lift minutes and one minute for boarding. These are scenario constants. A ride that ends exactly when a closure starts is valid. An overlap shifts the whole ride to the end of the closure, then the solver checks later closures. Zero spare minutes is feasible under these assumptions. The solver does not model queues, individual mobility, train delays, stairs, alternate lifts or stale information.

* **Probe** asks Qwen for a hub argument, checks the lift and retries only if the route fails. It skips model inference for the last remaining hub. This can reduce lookups when data is remote.
* **Join** checks all hubs locally before giving Qwen the updated table and verifying its selection. This measures what changing the lookup order alone buys.
* **Policy** uses the same local check. With multiple options, Qwen supplies one argument to `find_transfer` — `arrival`, `walking` or `buffer`. Python ranks the feasible options, breaking ties by earlier final arrival and then name. With one feasible option it verifies that option directly. With none it stops.

The harness controls which function is available at each step. The model selects its argument via constrained decoding. This is a narrow tool-use agent, with no free-form execution. The expected preference is kept out of the prompt. A separate reference solver enumerates every possible lift start minute and checks occupied minute sets. It never calls the agent's interval-jump logic.

## Reproduce

Tested on Windows with Python 3.12.10, [Sentry SDK 3.1.0](https://pypi.org/project/sentry-sdk/3.1.0/), [llama.cpp](https://github.com/ggml-org/llama.cpp) build 13513 (50e24fd01), and the official [Qwen2.5-Coder 1.5B Instruct Q4_K_M GGUF](https://huggingface.co/Qwen/Qwen2.5-Coder-1.5B-Instruct-GGUF/blob/main/qwen2.5-coder-1.5b-instruct-q4_k_m.gguf). No weights, executables or external dependency sources are included. Use an existing Python environment with the packages in `requirements.txt`. If preparing a new environment offline, install those wheels from a trusted local wheelhouse.

Run these checks from this directory without a model.

```powershell
python -m unittest -v
python audit.py
python audit.py evidence/pilot.jsonl --pilot
python generalize.py audit
python build_replay.py
```

Set two local paths for inference. The program checks the model SHA-256 and never downloads it.

```powershell
$env:LIFT_BIN = 'C:\local\llama-completion.exe'
$env:LIFT_MODEL = 'C:\local\qwen2.5-coder-1.5b-instruct-q4_k_m.gguf'
python run.py --case P03 --strategy probe
python run.py --case P03 --strategy join
python run.py --case P03 --strategy policy
python run.py --case T070 --strategy policy
python run.py --suite benchmark --save repeat.jsonl
python audit.py repeat.jsonl
python generalize.py freeze new-check
python generalize.py run new-check
python generalize.py audit new-check
```

For an optional cross-check, point `LIFT_TOKENIZER` at the local `llama-tokenize` executable from the same build, keep `LIFT_MODEL` set and run `python token_check.py`. This reconstructs prompts from fixtures and decision order, then counts token IDs for both prompts and generated arguments. It performs no inference. The included recordings matched across 165 chats and 94 distinct strings.

Outputs must be new paths. The main suite runs serially for several minutes. No server is required. The local executable must support `--offline`, the completion grammar and the measured performance counter format. A parse failure stops the run. The executable starts afresh per chat, uses one CPU thread, no GPU layers, greedy sampling, seed 7, a 512-token context and a 12-token generation cap. Each full CLI invocation verifies model bytes once before agent timing starts. Model startup inside a chat is timed. Agent time excludes SDK flushing, file writes and the independent evaluation. Different machines and builds can change times or decisions.

## Evidence and interpretation

See [RESULTS.md](RESULTS.md) for the measured comparison. Each line in the JSONL files stores a synthetic decision record and exact serialized envelope strings. The `envelopes` field is the actual SDK boundary. The fields outside it, such as arguments and checks, are separate local observations. No prompt, station name, request, model text or tool payload is manually attached to a span.

* `evidence/pilot.jsonl` holds the original four development cases across three strategies. Probe was captured before implementing the other two methods. The results were assembled from the original local files. The replay uses those IDs.
* `evidence/benchmark.jsonl` holds 144 main runs. `evidence/source.sha256` pins the six files that generated them. Each of the six possible strategy orders occurs four times in pass one. Pass two reverses the whole sequence. The schedule seed is 320.
* `evidence/film.jsonl` holds the four separate runs shown in the video. Their IDs and times differ from the pilot and benchmark.
* `evidence/generalization/plan.json` contains the timestamped plan, seed, case labels and digests. `runs.jsonl` contains 18 new Policy runs. The original harness did not change. The script checks that the new requests are distinct and all three priorities identify distinct hubs per scenario.
* `audit.py` replays tool dispatch, validates each envelope, matches sibling spans and counters, checks feasibility and scores against the reference solver. `test_margin.py` uses a labelled test double for dispatch unit tests only. `test_evidence.py` validates the saved real runs. The archives are inspectable records, not independently signed attestations.

## Sentry boundary

The [Python manual instrumentation guide](https://docs.sentry.io/platforms/python/agent-tracing/manual-instrumentation/) describes the agent, chat and tool spans. See also the [SDK options](https://docs.sentry.io/platforms/python/configuration/options/). This CLI has no upload mode. It uses a reserved invalid DSN, an in-memory transport, disabled automatic integrations, explicit collection opt-outs, no error events or sessions, and a Python audit hook denying socket events. The child is a trusted local binary invoked in offline mode with a restricted environment. The Python hook does not sandbox native subprocesses.

The SDK internally populates some runtime attributes before its callback. The callback rebuilds the name and attributes from an allowlist of enum values and bounded numbers. A second guard rejects unexpected serialized headers, body fields and span types before retaining bytes. Raw local execution diagnostics are not saved. Tests inject canaries into the scope and manual attributes. Never use real conversations or credentials with this prototype.

Local traces establish SDK emission only. No inference about the Sentry backend, dashboards, pricing or ingestion can be made from the local transport.

## Credits

Original synthetic fixtures, application and experiment developed with OpenAI Codex. Codex contributed code, tests, local execution, analysis, replay, video and writing. Qwen performed the recorded model decisions. The [Qwen model card](https://huggingface.co/Qwen/Qwen2.5-Coder-1.5B-Instruct-GGUF) specifies Apache-2.0. Other dependencies remain under their respective terms. No third-party service credentials, proprietary passenger data or model files are distributed.
