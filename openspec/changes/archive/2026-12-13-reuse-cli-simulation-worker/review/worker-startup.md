# One-shot startup baseline

## Environment

- Source checkout: `codex/issue-237-warm-worker` at the #237 implementation base from `origin/dev`.
- Interpreter: Python 3.11.14 from the repository virtual environment.
- Host: Windows 11 Home, build 10.0.26300, AMD Ryzen AI 9 365, 10 cores and 20 logical processors.
- Memory at capture: 31.0 GiB total, approximately 12.0 GiB available after the runs.
- Data: local 2025 Melbourne raw/featured data and local model weights. `F1_STRAT_DATA_ROOT` pointed at the existing repository data directory.
- Network: `HF_HUB_OFFLINE=1`, `TRANSFORMERS_OFFLINE=1`, and `--no-llm`. No provider client or paid LLM call was used.
- Radio source: local corpus reported as 14 radios and 90 RCMs for both runs. Laps 5-7 matched zero radio messages and two RCMs; output reported the corpus source, not a synthetic fallback.
- Cache: each command used a fresh Python process. The model weights were already local. The OS/file cache was not cleared, so the second process may benefit from files read by the first.

## Commands and results

Commands ran from the issue worktree with the environment above. PowerShell's `Stopwatch` measured process wall time from immediately before launching Python until exit.

| Mode | Command | Exit | Process wall | CLI simulation wall | Lap result |
|---|---|---:|---:|---:|---|
| Single Driver | `python scripts/f1_sim.py Melbourne NOR McLaren --laps 5-7 --no-llm` | 0 | 31.53 s | 2.3 s | 3/3 OK, STAY_OUT x3 |
| H2H | `python scripts/f1_sim.py Melbourne NOR McLaren --laps 5-7 --rival VER --no-llm` | 0 | 23.57 s | 2.1 s | 3/3 OK, rival VER rendered |

The full process time includes Python and dependency imports, PMV startup, local data/model loading and the simulation. The CLI's own wall time starts after prewarm and is not comparable to the proposed T0-T1 metric.

## Timing limits

The current one-shot PMV does not expose provider-selection T0, pre-`run_lap` T1, or post-render T2. They are therefore recorded as not observable for this baseline rather than inferred from the summary. The worker implementation must expose those markers directly and keep T2 separate from T0-T1.

## Persistent worker verification

The installed `f1-strat.exe` was driven through its numbered prompts with local Melbourne 2025 data, NOR, laps 5-7 and no-LLM. It exited 0, displayed `All 3 lap(s) OK` and `STAY_OUT·3`, and used the real 14-radio/90-RCM corpus without a synthetic fallback. Full process time was 36.14 s; the in-run summary reported 3.3 s. The companion `RunResult` samples below exercise the same parent preflight and worker path directly.

### Cold and warm samples

The worker ran Melbourne 2025, NOR, McLaren, laps 5 and 6. The first request for each profile started a fresh process. Five consecutive requests reused that PID. T0 was recorded at provider selection, before command construction and parent preflight. T1 was recorded immediately before the first inference. T2 marks the first valid recommendation displayed.

All 18 timed matrix requests and both additional provider switches returned two `OK` laps, a healthy worker, a successful prewarm and the local corpus of 14 radios and 90 race-control messages. The collector matched each structured recommendation to the visible decision column for laps 5 and 6 and checked the terminal summary. The decision shown for each lap is in the last column. Times are in seconds and RSS is in MiB.

| Provider | Worker PID | Cold T0–T1 / T0–T2 | Warm T0–T1 samples | Median / worst | Warm T0–T2 samples | Median / worst | Peak RSS | Exact decision on laps 5 and 6 |
|---|---:|---:|---|---:|---|---:|---:|---|
| No-LLM | 13468 | 23.643 / 25.536 | 2.747, 2.524, 2.880, 2.627, 2.846 | 2.747 / 2.880 | 2.914, 2.651, 3.085, 2.836, 3.022 | 2.914 / 3.085 | 1852.1 | STAY_OUT |
| OpenAI | 26464 | 28.040 / 31.712 | 3.085, 2.197, 2.571, 2.894, 2.139 | 2.571 / 3.085 | 3.345, 2.358, 2.791, 3.132, 2.291 | 2.791 / 3.345 | 1891.8 | STAY_OUT·NTRL·BAL |
| LM Studio | 28328 | 28.370 / 31.845 | 2.391, 2.562, 2.068, 2.851, 2.572 | 2.562 / 2.851 | 2.642, 2.823, 2.372, 3.020, 2.855 | 2.823 / 3.020 | 1893.9 | STAY_OUT·NTRL·BAL |

All three warm medians met the five-second target. RSS sampled after each request, with the cold request listed first:

- No-LLM RSS in run order (MiB): 1773.5, 1806.2, 1818.5, 1828.9, 1837.2, 1852.1.
- OpenAI RSS in run order (MiB): 1829.0, 1863.9, 1875.5, 1886.0, 1889.3, 1891.8.
- LM Studio RSS in run order (MiB): 1826.0, 1861.5, 1871.9, 1882.9, 1888.5, 1893.9.

### Resource construction

Each cell gives the number of process-cached instances first observed or replaced before and after T1. The warm column applies to each of the 15 warm requests. The two additional cold requests after provider switches matched the initial cold inventory for their respective profiles.

| Resource | No-LLM cold | OpenAI cold | LM Studio cold | Each warm request |
|---|---:|---:|---:|---:|
| `N25.agent` | 1 / 0 | 1 / 0 | 1 / 0 | 0 / 0 |
| `N26.agent` | 0 / 0 | 1 / 0 | 1 / 0 | 0 / 0 |
| `N26.no-llm.agent` | 0 / 1 | 0 / 0 | 0 / 0 | 0 / 0 |
| `N27.agent` | 0 / 0 | 1 / 0 | 1 / 0 | 0 / 0 |
| `N27.no-llm.agent` | 0 / 1 | 0 / 0 | 0 / 0 | 0 / 0 |
| `N27.react_agent` | 0 / 0 | 0 / 1 | 0 / 1 | 0 / 0 |
| `N28.agent` | 0 / 0 | 1 / 0 | 1 / 0 | 0 / 0 |
| `N28.react_agent` | 0 / 0 | 0 / 1 | 0 / 1 | 0 / 0 |
| `N29.chat_openai` | 0 / 0 | 0 / 1 | 0 / 1 | 0 / 0 |
| `N29.pipeline.agent` | 1 / 0 | 1 / 0 | 1 / 0 | 0 / 0 |
| `N29.pipeline.pipeline` | 1 / 0 | 1 / 0 | 1 / 0 | 0 / 0 |
| `N30.chat_openai` | 0 / 0 | 0 / 1 | 0 / 1 | 0 / 0 |
| `N30.whisper.agent` | 0 / 0 | 0 / 0 | 0 / 0 | 0 / 0 |
| `N30.whisper.model` | 0 / 0 | 0 / 0 | 0 / 0 | 0 / 0 |
| `N31.agent` | 0 / 0 | 0 / 1 | 0 / 1 | 0 / 0 |
| `RAG.encoder` | 0 / 0 | 0 / 0 | 0 / 0 | 0 / 0 |

A separate observer on the actual `ChatOpenAI` constructor recorded every successful construction in each Python process. Each rich cold request created one client apiece in the situation, pit, radio, RAG and orchestrator agents, all after T1. The radio and RAG constructor events matched the worker's cached client snapshots. The rich warm requests and every no-LLM request recorded zero client constructions. Melbourne's transcripts were already cached, so the Whisper transcriber and model were absent. The focused test exercises the real lazy-load method with a stand-in checkpoint. The deterministic RAG response made no retrieval tool call, so the encoder was also absent from this matrix.

### Provider switches and fallback

Each switch includes stopping the prior worker and running preflight, model setup and inference in a new process. The five-second warm target applies to same-provider reuse.

| From | To | PID change | T0–T1 (s) | T0–T2 (s) | RSS (MiB) |
|---|---|---|---:|---:|---:|
| No-LLM | OpenAI | 13468 → 26464 | 28.040 | 31.712 | 1829.0 |
| OpenAI | LM Studio | 26464 → 28328 | 28.370 | 31.845 | 1826.0 |
| LM Studio | OpenAI | 28328 → 28796 | 24.168 | 27.657 | 1838.3 |
| OpenAI | No-LLM | 28796 → 65828 | 27.130 | 28.978 | 1773.7 |

A separate forced startup failure ran the actual one-shot `f1_sim.py` fallback in PID 71764. It exited 0, printed `All 2 lap(s) OK`, showed `STAY_OUT·NTRL·BAL` on both laps and made eight intercepted OpenAI requests.

### Offline controls and rejected attempts

The parent, five worker processes and fallback recorded guard activation under PIDs 8028, 13468, 26464, 28328, 28796, 65828, 71764. The network-event file was created empty before startup and remained empty. The deterministic HTTPX transport intercepted 64 requests routed to OpenAI, including eight from the fallback, and 48 routed to LM Studio. Each rich worker request used six `gpt-4.1-mini` calls and two `gpt-5.4-mini` calls through the fake transport. The no-LLM worker made zero HTTPX requests. A separate test intentionally attempted DNS and a loopback connection and verified that both were blocked and logged. No live model calls were made.

The final run accepted all 20 worker requests and the fallback. An earlier instrumented run was excluded in full because the terminal parser assumed a layout without a lap number column. The collector now pins a width that retains the lap and decision columns and checks both. A subsequent smoke run passed for the real OpenAI worker and forced fallback before the final matrix. An earlier baseline command also stopped in preflight after using the wrong local data path. These attempts contribute no timings above.

### Host and cache conditions

Python 3.11.14 on Windows 11 Home build 10.0.26300, AMD Ryzen AI 9 365 with 20 logical processors, 31764 MiB RAM with 11113 MiB available at startup. The NVIDIA GeForce RTX 5070 Laptop GPU has 8151 MiB total. After every worker request, `nvidia-smi` reported 3808 MiB used and 4084 MiB free across the whole device. The OS file cache was left in place, the models and corpus were already local, the Hugging Face and application offline flags were set and credentials were dummy values. T0–T2 includes synthetic provider responses.

The temporary measurement harness and per-process logs were removed after recording the accepted runs, resource counts, transitions and host conditions above. The reusable offline guard remains in `tests/cli/offline_probe/` and is exercised by the provider transport tests.
