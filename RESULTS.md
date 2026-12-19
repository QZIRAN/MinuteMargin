# Minute Margin · Results

**The first pass used 4,021 tokens for Probe and 1,207 for Policy.** An independent minute-grid solver agreed with 12 and 22 of the respective 24 answers. These are synthetic, local measurements. The 24 trips are eight timetable conditions crossed with three preferences. Repetition checks consistency and adds no new cases.

## First pass

| Strategy | Exact answer | Model calls | Tool calls | Input | Output | Total tokens | Median | p95 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Probe | 12/24 | 31 | 61 | 3,971 | 50 | 4,021 | 3.080 s | 6.640 s |
| Join | 13/24 | 18 | 45 | 2,266 | 30 | 2,296 | 2.775 s | 3.222 s |
| Policy | 22/24 | 18 | 45 | 1,189 | 18 | 1,207 | 2.158 s | 2.257 s |

The reversed second pass repeated every model argument sequence. Its median times were 3.055, 2.815 and 2.127 s respectively. All 144 answers respected the synthetic hard limits or correctly reported no route. A feasible answer could still be inferior for the rider's preference.

## Both passes, 48 runs per strategy

| Strategy | Model calls | Tool calls | Total spans | Input | Output | Total tokens | Median | p95 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Probe | 62 | 122 | 232 | 7,942 | 100 | 8,042 | 3.064 s | 6.640 s |
| Join | 36 | 90 | 174 | 4,532 | 60 | 4,592 | 2.783 s | 3.217 s |
| Policy | 36 | 90 | 174 | 2,378 | 36 | 2,414 | 2.149 s | 2.257 s |

Policy used 70.0% fewer tokens, with a 29.9% lower median and 66.0% lower p95 than Probe on this workload. Medians use the two middle observations. The p95 is the nearest rank. Root span times include fresh-process startup per chat. A shared model server would have a different latency profile. All strategies incurred **$0 in metered inference API charges**. Hardware, electricity and external observability costs were not measured. No cloud price is imputed.

The chat spans record llama.cpp prompt evaluations and generated completion tokens evaluated before the stop marker. The parser requires an explicit end marker and verifies the total counter. The short outputs reflect constrained arguments. These are local inference counts, not a provider invoice.

An additional check with the separate llama-tokenize executable and the same GGUF reconstructed the prompts and tokenized the chosen arguments. There were no discrepancies in the 134 main chats (14,852 input and 196 output tokens across all three methods), 10 pilot chats, 3 recorded demo chats or 18 follow-up chats. This checks counter interpretation with the same tokenizer implementation.

## Why the change helped

* On the first pass, 814 of Probe's 4,021 tokens went to second and later calls. For example, T070 used 235 tokens across two chats and four tools before ruling out all stations. Both other strategies used one local tool, no chats and no tokens. This is a genuine early exit. A model cannot make an infeasible timetable feasible.
* Join removed retries but fixed just one more route. For the same 18 first-pass trips that required a choice, Join and Policy each made 18 model calls. The smaller policy prompt and constrained objective cut 2,296 tokens to 1,207 and improved 7/18 route matches to 16/18. Policy delegates comparison to code. This comparison does not isolate prompt wording from the change in tool contract.
* Among those same 18 multiple-option trips, Probe matched 6/18 and used 2,990 tokens. Restricting evaluation to multiple options therefore still shows an improvement. There were also three one-option and three no-option trips.
* Compared with Probe, Policy improved 11 trips, regressed on T032 and left the other 12 unchanged in match status. On T032, “unhurried” became an arrival request. Dune had two spare minutes and Cove had eight. The backslide cost six minutes of buffer. T011 remained wrong in both strategies.

## Cases worth inspecting

All IDs below are local trace prefixes. Search the indicated file or open the replay. Logs with the same case key in a different file represent separate invocations.

| File and case | Probe | Join | Policy | Finding |
| --- | --- | --- | --- | --- |
| Pilot P03 | 1b4c6435 | 5a747d04 | e66f6efe | A successful lift check concealed an eight-minute wait. Bell has three spare minutes and Cove has zero. |
| Main T070 pass 1 | e6d2f66f | 88f132ab | ef599753 | The two chats were avoidable. No route met all limits. |
| Main T051 pass 1 | 40472773 | 578d91e6 | e4e7d4b4 | The model chose buffer instead of walking. Bell won under both objectives. |
| Main T032 pass 1 | be01ae75 | 2d40f061 | 6753daf0 | A correct baseline became a wrong Policy selection. |
| Main T011 pass 1 | 107c0305 | 019d6be0 | 3ad55428 | Walking 150 m at Cove instead of 50 m at Bell. |

In each pass, Policy misread 4/18 prompts that required inference. T041 and T051 still matched the optimum because distinct priorities happened to identify the same hub. T011 and T032 changed the answer. The other six trips required no interpretation. The manual preference preview is an unscored interface feature.

## Separate generalization check

The plan was frozen at 2026-12-19 21:53:41.502406 UTC, after inspecting the main results. Seed 32122026 shuffles 18 newly authored requests in six balanced blocks. There is a single Policy run per request. The model, grammar, prompts, weights and main program were unchanged. Each block has a unique, distinct winner for each priority. In these conditions an incorrect intent cannot yield a correct station.

| Intended preference | Predicted arrival | Predicted walking | Predicted buffer | Intent matches | Route matches |
| --- | ---: | ---: | ---: | ---: | ---: |
| Arrival | 6 | 0 | 0 | 6/6 | 6/6 |
| Walking | 1 | 2 | 3 | 2/6 | 2/6 |
| Buffer | 0 | 0 | 6 | 6/6 | 6/6 |

Total 14/18 intents and 14/18 routes matched, with 0 lucky matches by construction. The panel consumed 1,280 tokens. Every missed request involved walking.

| Case | Interpreted as | Model choice | Walking optimum | Extra walk |
| --- | --- | --- | --- | ---: |
| G011 | Arrival | Ash | Bell | 150 m |
| G021 | Buffer | Cove | Bell | 100 m |
| G041 | Buffer | Dune | Bell | 50 m |
| G061 | Buffer | Cove | Bell | 100 m |

The follow-up tests English paraphrases on one tiny fictional network. Its authored requests and intended labels are not rider research. It cannot estimate general accessibility, language or safety performance. This motivated a direct preference control so a person can correct the interpretation without another model call. No follow-up observations are pooled with the main benchmark.
