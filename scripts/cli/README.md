# Strategy CLI

`f1-strat` launches the `scripts/f1_sim.py` wrapper. Both `f1-strat` and
`f1-sim` reach the original runner (PMV) in `scripts/run_simulation_cli.py`.
The wizard reads participants, teams and lap limits from
`data/raw/<year>/<gp>/laps.parquet`.

## How to run

```
python scripts/f1_cli.py
```

## Opt-in simulation

[`simulate.py`](simulate.py) coordinates the opt-in simulation under
`scripts/cli`. Run this command from the repository root with local Melbourne
2025 data and model files already in place. It skips first-run downloads and
real radio processing.

```bash
python -m scripts.cli.simulate Melbourne NOR McLaren --year 2025 --laps 5-7 --interval 0 --no-llm --no-first-run --no-real-radios --raw-dir data/raw/2025 --featured data/processed/laps_featured_2025.parquet
```

## State lifetime

Each `run_cli` call creates a new replay, radio and race-control session,
decision memory, summary, and Live renderer. Those objects are discarded when
the call returns, so a second call starts with a fresh race and decision
history. Process-level model clients are outside this per-run state contract.
A warm session in #237 must keep one provider for the process lifetime or
rebuild cached clients before switching providers. The two-run state regression
is in [`test_simulate.py`](../../tests/cli/test_simulate.py).

## Modes

- **Single Driver** — full per-lap simulation for one driver in one race.
- **Head-to-Head** — full simulation for Driver 1; Driver 2 is tracked as a
  rival in the *same* run via the `--rival` flag passed to
  `run_simulation_cli.py` (no second subprocess).

## Module layout

- `theme.py` — F1 brand palette (`F1_RED`, `F1_AMBER`, `F1_GREEN`, `F1_WHITE`,
  `F1_GRAY`), shared Rich `console` singleton, and the ASCII welcome banner.
- `pickers.py` — `_arrow_pick` primitive (Windows `msvcrt` + POSIX `termios`
  branches), all interactive prompts (`pick_mode`, `pick_race`, `pick_driver`,
  `pick_rival_code`, `pick_laps`, `pick_provider`,
  `ask_again`), plus `discover_races(repo_root, year)` and the
  race-scoped `_load_driver_data(repo_root, gp_name)` parquet lookup.
- `runner.py` — `build_sim_cmd(...)` builds the argv for
  `f1_sim.py`, `run_subprocess(cmd)` executes it with
  `PYTHONIOENCODING=utf-8` + `PYTHONUTF8=1`, and `run_single` / `run_h2h` are
  the two wizard flows.
- `../f1_cli.py` — top-level entry point. Loops `pick_mode` →
  `run_single` / `run_h2h` until the user picks Quit.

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
