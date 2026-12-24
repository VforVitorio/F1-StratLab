"""``f1-webapp`` console script wrapper.

Exposed via ``[project.scripts]`` in ``pyproject.toml`` so an installed
checkout gives the user a single-command launcher for the post-race web
app (FastAPI backend + React SPA) alongside ``f1-sim`` (CLI) and
``f1-arcade`` (race replay + the two PITWALL windows).

Running this module delegates to ``docker compose up`` at the repo root:
compose is the canonical way to serve the web app (nginx serves the built
SPA on :8501 and reverse-proxies /api to the backend on :8000). Extra CLI
arguments are forwarded verbatim (``--build``, ``-d``, etc.) so existing
compose knobs keep working.

--- WHERE TO CHANGE IF THE WEB APP DEPLOYMENT CHANGES ---
The compose file lives at the repo root (``docker-compose.yml``); the
webapp service and ports are defined there and in
``src/telemetry/docker-compose.yml``. If the web app ever gains a native
(no-Docker) serving mode, this wrapper is the place to route it.
"""

from __future__ import annotations

import argparse
import os
import shlex
import shutil
import subprocess
import sys
from pathlib import Path

WEBAPP_URL = "http://localhost:8501"
BACKEND_URL = "http://localhost:8000"

USAGE = f"""f1-webapp: launch the F1 StratLab web app (FastAPI backend + React SPA).

Runs `docker compose up` from the repo root and serves:
  web app  {WEBAPP_URL}
  backend  {BACKEND_URL}

Use a source checkout with submodules. Docker is needed only for Compose.
Use --provider chatgpt for the local subscription app on 127.0.0.1:5188.
Use --provider {{lmstudio,openai}} to override F1_LLM_PROVIDER for Compose,
or --no-llm to browse data with inference disabled.
Extra arguments are forwarded to `docker compose up` verbatim
(e.g. `f1-webapp --build`, `f1-webapp -d`). Stop with Ctrl+C or
`docker compose down` from the repo root.
"""


def main() -> int:
    """Launch the web app stack with ``docker compose up``.

    Resolves the compose file relative to this file so the wrapper works
    from any working directory of a source checkout. Fails with a clear
    message when Docker or the compose file is missing (a wheel install
    without the repo cannot run the web app: the containers build from
    the source tree). Propagates the child process's exit code.
    """
    if "--help" in sys.argv[1:] or "-h" in sys.argv[1:]:
        print(USAGE)
        return 0

    repo_root = Path(__file__).resolve().parent.parent
    compose_file = repo_root / "docker-compose.yml"
    if not compose_file.exists():
        print(
            f"f1-webapp: cannot find {compose_file} — the web app runs from a "
            "source checkout (git clone --recurse-submodules), not from an "
            "installed wheel.",
            file=sys.stderr,
        )
        return 2

    parser = argparse.ArgumentParser(prog="f1-webapp", add_help=False, allow_abbrev=False)
    parser.add_argument("--provider", metavar="{lmstudio,openai,chatgpt}")
    parser.add_argument("--no-llm", action="store_true")
    args, compose_args = parser.parse_known_args()
    if any(arg.split("=")[0] == "--no-recreate" for arg in compose_args):
        parser.error("Remove --no-recreate so Compose can apply the selected provider mode.")

    if str(repo_root) not in sys.path:
        sys.path.insert(0, str(repo_root))
    from scripts.cli.pickers import resolve_launch_provider
    from scripts.cli.setup_run import load_cli_env
    from src.f1_strat_manager.provider import ProviderError

    # Compose loads its own .env. Forward only the provider decisions from this launcher.
    env = os.environ.copy()
    dotenv_path = repo_root / ".env"
    if not args.no_llm and args.provider is None:
        load_cli_env(dotenv_path, no_llm=False)
    try:
        provider = resolve_launch_provider(
            args.provider,
            no_llm=args.no_llm,
            dotenv_path=dotenv_path,
            no_llm_label="Browse data with inference disabled",
            allow_chatgpt=True,
        )
    except ProviderError as error:
        if args.provider is not None:
            parser.error(f"{error} Use --provider openai, --provider lmstudio or --no-llm.")
        print(f"{error} The web app will start with strategy inference disabled.", file=sys.stderr)
    except (EOFError, KeyboardInterrupt):
        print("\nInterrupted.", file=sys.stderr)
        return 130
    else:
        # A blank, present value also disables the backend's chat-only alias.
        env["F1_LLM_PROVIDER"] = provider or ""

    if env.get("F1_LLM_PROVIDER") == "chatgpt" and not args.no_llm:
        if compose_args:
            parser.error("The local ChatGPT host does not take Docker options.")
        telemetry = repo_root / "src" / "telemetry"
        python = telemetry / ".venv" / ("Scripts/python.exe" if os.name == "nt" else "bin/python")
        if not python.is_file() or not (telemetry / "webapp/dist/index.html").is_file():
            parser.error("Prepare src/telemetry with uv sync and build its webapp first.")
        env.pop("OPENAI_API_KEY", None)
        env.pop("F1_CHATGPT_CHAT_MODEL", None)
        env.pop("F1_CHATGPT_CHAT_EFFORT", None)
        env.update(
            F1_CHATGPT_LOCAL="1",
            F1_HOST="127.0.0.1",
            F1_PORT="5188",
            F1_COMPOSE="false",
            F1_MCP_ENABLED="false",
            PYTHON_DOTENV_DISABLED="1",
            PYTHONPATH=os.pathsep.join((str(repo_root), str(telemetry))),
            FRONTEND_URL="http://127.0.0.1:5188",
        )
        return subprocess.call(
            [str(python), "-m", "src.f1_strat_manager.plan_web"], cwd=repo_root, env=env
        )
    if shutil.which("docker") is None:
        print("f1-webapp: docker not found on PATH. Install Docker Desktop.", file=sys.stderr)
        return 2
    cmd = ["docker", "compose", "up", *compose_args]
    print(f"$ {' '.join(shlex.quote(arg) for arg in cmd)}", file=sys.stderr)
    print(f"web app: {WEBAPP_URL}  ·  backend: {BACKEND_URL}", file=sys.stderr)
    return subprocess.call(cmd, cwd=repo_root, env=env)


if __name__ == "__main__":
    sys.exit(main())
