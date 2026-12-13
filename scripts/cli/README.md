# Strategy CLI

`f1-strat` runs the interactive wizard with a reusable simulation worker. The
wizard reads participants, teams and lap limits from `data/raw/<year>/<gp>/laps.parquet`.
The `f1-sim` console command maps to `scripts.f1_sim:main` and delegates to the
protected TFG prototype runner (PMV) in `scripts/run_simulation_cli.py`.

## How to run

```
python scripts/f1_cli.py
```

## Standalone simulation

[`simulate.py`](simulate.py) runs the same simulation as the wizard worker.
This command uses local Melbourne 2025 data and model files and skips
first-run downloads and real radio processing.

```bash
python -m scripts.cli.simulate Melbourne NOR McLaren --year 2025 --laps 5-7 --interval 0 --no-llm --no-first-run --no-real-radios --raw-dir data/raw/2025 --featured data/processed/laps_featured_2025.parquet
```

## State lifetime

Each run creates fresh replay, radio and race-control state, decision memory,
summary and renderer. The child can reuse cached model resources across runs.

## Worker lifecycle

The parent runs the `f1-sim` preflight for 2025 before starting a child or
dispatching a run. It reuses a live worker for the same provider mode
(OpenAI, LM Studio or No LLM) and replaces the worker when the mode changes.
The wizard closes the worker on exit.

Startup has 30 seconds to receive `READY`. The 30-minute no-progress deadline
starts just before sending `RUN`. Each `PROGRESS` message for the accepted run
resets it. A startup failure before `RUN` sending begins can invoke `f1-sim`
once as a fallback. Once sending begins, the parent never replays the run. A send failure, lost
connection, protocol error or timeout stops the worker.

`RunResult` records the radio-corpus counts, each `OK`, `ERROR`, `DNF` and
`INCOMPLETE` lap, the fatal exception type, timing markers and resource
constructions before and after T1.
The run summary names `DNF` and `INCOMPLETE` outcomes and never marks them as
all-OK. An exception after completed laps keeps the counts and timestamps
already collected, adds the exception type and retires the worker. Resource
construction counts distinguish objects created before and after T1. If the
fallback process starts, the wizard reports its exit status with lap outcomes
unknown to the parent. If it cannot start, the wizard reports that no run took
place.

At run exit the worker closes any open cached Qdrant client and keeps the
encoder. The next retrieval can reopen the store. The
[RAG storage lifecycle](../../src/rag/README.md#local-storage-lifecycle)
describes lock handling and worker retirement.

## Modes

- **Single Driver** simulates one driver lap by lap.
- **Head-to-Head** simulates Driver 1 and tracks Driver 2 via `--rival` in the same run.

## Module layout

- `theme.py` contains the F1 brand palette (`F1_RED`, `F1_AMBER`, `F1_GREEN`, `F1_WHITE`,
  `F1_GRAY`), shared Rich `console` singleton, and the ASCII welcome banner.
- `pickers.py` contains the `_arrow_pick` primitive (Windows `msvcrt` + POSIX `termios`
  branches), all interactive prompts (`pick_mode`, `pick_race`, `pick_driver`,
  `pick_rival_code`, `pick_laps`, `pick_provider`,
  `ask_again`), plus `discover_races(repo_root, year)` and the
  race-scoped `_load_driver_data(repo_root, gp_name)` parquet lookup.
- `runner.py` builds and validates the argument list, dispatches both wizard
  modes and reports the result. The one-shot subprocess inherits the terminal
  and sets `PYTHONIOENCODING=utf-8` and `PYTHONUTF8=1`.
- `worker.py` owns the child process and its private pipe.
- `simulate.py` runs the lap loop and returns a `RunResult`.
- `../f1_cli.py` owns the wizard loop and the worker supervisor.

## Adding a new picker

1. Write the prompt helper in `pickers.py` (use `_arrow_pick` for menus, or
   `Prompt.ask` for free-text).
2. Wire the call into `runner.py:run_single` and/or `run_h2h`, and forward
   the value into `build_sim_cmd` as a new kwarg + corresponding `cmd.extend`.

## Windows note

The package enables VT-100 processing on Windows via `ctypes`
`SetConsoleMode(GetStdHandle(-11), 7)` so ANSI escape codes (cursor moves,
colors, the red `❯` cursor) render correctly in `cmd.exe` and Windows
Terminal. The call is a no-op on non-Windows platforms.
