"""Entry point for the `f1-arcade` console script.

Default entry shows an in-window menu so the user picks year / round /
drivers / team / strategy-mode with keyboard nav, then loads and launches
the replay from there. The `--viewer` flag is kept as a regression-friendly
shortcut that skips the menu when explicit CLI flags are supplied.
"""

from __future__ import annotations

import argparse
import logging
import os
import sys
from typing import TYPE_CHECKING

from dotenv import load_dotenv

from src.arcade.config import SCREEN_HEIGHT, SCREEN_WIDTH, WINDOW_TITLE
from src.f1_strat_manager.provider import ProviderError, resolve_launch_provider

if TYPE_CHECKING:
    import arcade
    from src.arcade.views import LaunchConfig

# Load repo-root ``.env`` so OPENAI_API_KEY / F1_LLM_PROVIDER / HF_TOKEN are
# available to the agents spawned by the local strategy pipeline: the CLI
# and backend do the same (``scripts/run_simulation_cli.py`` header) but
# the arcade used to skip this step and silently fell back to whatever was
# already exported in the shell.
load_dotenv()

logging.basicConfig(level=logging.INFO, format="%(levelname)s: %(message)s")
logger = logging.getLogger(__name__)


def main() -> None:
    """Parse CLI, create the Window, dispatch to menu (default) or --viewer shortcut."""
    args = _parse_args()
    if sys.platform == "win32":
        # pyglet selects audio during Arcade import. XAudio2 can fail at interpreter
        # shutdown (0xc000071c) even when the replay plays no sound.
        preferred = os.getenv("PYGLET_AUDIO", "").strip() or os.getenv("ARCADE_SOUND_BACKENDS", "")
        drivers = [name.strip() for name in preferred.split(",") if name.strip()]
        os.environ["PYGLET_AUDIO"] = ",".join(drivers) or "openal,directsound,silent"
    import arcade

    viewer_config = _viewer_config(args) if args.viewer else None
    window = arcade.Window(SCREEN_WIDTH, SCREEN_HEIGHT, WINDOW_TITLE, resizable=True)
    if viewer_config is not None:
        _show_viewer_directly(window, viewer_config)
    else:
        _show_menu(window, provider=args.provider)
    arcade.run()


def _parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        prog="f1-arcade",
        description="F1 StratLab - visual race replay.",
    )
    parser.add_argument(
        "--viewer", action="store_true", help="Skip the menu and boot straight into the replay."
    )
    parser.add_argument("--year", type=int, default=2024)
    parser.add_argument("--round", type=int, default=3)
    parser.add_argument("--driver", type=str, default=None)
    parser.add_argument("--driver2", type=str, default=None)
    parser.add_argument("--team", type=str, default="McLaren")
    parser.add_argument(
        "--strategy", action="store_true", help="Enable strategy overlay (requires year 2025)."
    )
    parser.add_argument(
        "--provider",
        metavar="{lmstudio,openai,chatgpt}",
        help="Choose the strategy provider for this run. Set F1_LLM_PROVIDER in .env to persist it.",
    )
    parser.add_argument(
        "--no-llm",
        action="store_true",
        help=(
            "Run the strategy layer on the deterministic profile (zero LLM "
            "clients, zero cost) instead of the LLM-synthesised one. Only "
            "takes effect with --viewer and --strategy; the in-window menu "
            "has no toggle for it yet."
        ),
    )
    return parser.parse_args()


def _show_menu(window: arcade.Window, *, provider: str | None = None) -> None:
    from src.arcade.views import MenuView

    window.show_view(MenuView(window, provider=provider))


def _viewer_config(args: argparse.Namespace) -> LaunchConfig:
    from src.arcade.views import LaunchConfig, MenuView

    # Only the flags that were actually passed override the defaults. An empty
    # `--driver` used to fall through to `_pick_default_driver`, which read the
    # loaded session; the form validates before anything is loaded, so an empty
    # string would now surface as "driver must be 3 letters". The menu's own
    # default stands instead, and `_show_replay` still swaps in a driver the
    # session really has if that one is absent from it.
    cfg = LaunchConfig(year=args.year, round_=args.round, team=args.team, provider=args.provider)
    if args.driver:
        cfg.driver_main = args.driver.upper()
    cfg.mode_two_drivers = bool(args.driver2)
    if args.driver2:
        cfg.driver_rival = args.driver2.upper()
    cfg.strategy_mode = args.strategy
    cfg.no_llm = args.no_llm
    if cfg.strategy_mode and not MenuView._validate(cfg):
        try:
            cfg.provider = resolve_launch_provider(cfg.provider, no_llm=cfg.no_llm)
        except ProviderError as exc:
            if cfg.provider is not None or not sys.stdin or not sys.stdin.isatty():
                raise SystemExit(
                    f"f1-arcade: {exc} Or pass --provider lmstudio, --provider openai, --provider chatgpt, or --no-llm."
                ) from exc
            cfg.provider = _prompt_provider()
    return cfg


def _prompt_provider() -> str:
    print("Choose a provider for this replay. Set F1_LLM_PROVIDER in .env for future launches.")
    while True:
        try:
            choice = input(
                "Enter lmstudio, chatgpt (plan) or openai (paid API), or press Enter to cancel: "
            )
        except (EOFError, KeyboardInterrupt) as exc:
            raise SystemExit("f1-arcade: Strategy launch cancelled.") from exc
        choice = choice.strip().lower()
        if not choice:
            raise SystemExit("f1-arcade: Strategy launch cancelled.")
        try:
            resolve_launch_provider(choice)
        except ProviderError:
            print("Enter lmstudio, chatgpt or openai.")
        else:
            return choice


def _show_viewer_directly(window: arcade.Window, cfg: LaunchConfig) -> None:
    """Use the menu's preparation path for a direct replay launch."""
    from src.arcade.views import MenuView

    view = MenuView(window)
    window.show_view(view)
    view.launch_with(cfg)


if __name__ == "__main__":
    main()
