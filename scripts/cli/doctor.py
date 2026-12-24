"""Report what the strategy CLI needs without running setup or inference."""

from __future__ import annotations

import ipaddress
import json
import os
import shutil
import socket
import subprocess
import sys
from importlib.metadata import PackageNotFoundError, version
from pathlib import Path

from src.f1_strat_manager.data_cache import _CRITICAL_MODEL_FILES, _find_repo_root

_REQUIRED_DISTRIBUTIONS = (
    "rich",
    "python-dotenv",
    "huggingface-hub",
    "numpy",
    "pandas",
    "pyarrow",
    "pydantic",
    "langchain-core",
    "scikit-learn",
    "xgboost-cpu" if sys.platform == "linux" else "xgboost",
    "lightgbm",
    "joblib",
    "torch",
    "transformers",
    "setfit",
    "openai-whisper",
    "librosa",
    "soundfile",
)

# The setup sentinels alone do not cover every file used during inference.
_REQUIRED_ASSETS = (
    *(f"models/{name}" for name in _CRITICAL_MODEL_FILES),
    "processed/laps_featured_2025.parquet",
    "processed/circuit_clustering/circuit_clusters_k4.parquet",
    "processed/sc_labeled/sc_labeled_2023_2025.parquet",
    "models/lap_time/xgb_laptime_delta_final.json",
    "models/lap_time/xgb_laptime_delta_feature_names.json",
    "models/nlp/bert_sentiment_v1/best_roberta_sentiment_model.pt",
    "models/nlp/intent_setfit_modernbert_v1/model.safetensors",
    "models/nlp/ner_v1/bert_bio_v1/bert_bio_state_dict.pt",
    "models/nlp/ner_v1/bert_bio_v1/model_config.json",
)
_LM_STUDIO_PORT = 1234
_LM_STUDIO_TIMEOUT = 0.5
_CUDA_TIMEOUT = 10
_MIN_SETUP_FREE_GIB = 15
_GIB = 1024**3


def _check_python() -> bool:
    python = ".".join(map(str, sys.version_info[:3]))
    if (3, 11, 5) <= sys.version_info[:3] < (3, 13):
        print(f"[OK] Python {python}")
        return True
    print(f"[FAIL] Python {python}. Use Python >=3.11.5,<3.13.")
    return False


def _check_layout(root: Path, source: bool) -> bool:
    print("[OK] Layout - source checkout" if source else "[OK] Layout - installed tool")
    telemetry = root / "src" / "telemetry"
    if (telemetry / "backend" / "main.py").is_file() and (
        not source or (telemetry / ".git").exists()
    ):
        print("[OK] Telemetry - present")
        return True
    if source:
        print("[FAIL] Telemetry submodule missing. Run git submodule update --init src/telemetry.")
        return False
    print("[WARN] Telemetry absent from the installed tool. Only the web app needs it.")
    return True


def _installed(name: str) -> bool:
    try:
        version(name)
    except PackageNotFoundError:
        return False
    return True


def _check_dependencies(repair: str) -> bool:
    missing = [name for name in _REQUIRED_DISTRIBUTIONS if not _installed(name)]
    if missing:
        print(f"[FAIL] Dependencies missing - {', '.join(missing)}. {repair}")
        return False
    print("[OK] Dependencies - CLI package metadata present")
    return True


def _effective_env(path: Path) -> tuple[dict[str, str], bool]:
    """Mirror load_dotenv's environment precedence, including interpolation."""
    env = dict(os.environ)
    if env.get("PYTHON_DOTENV_DISABLED", "").casefold() in {"1", "true", "t", "yes", "y"}:
        print("[OK] Dotenv - disabled by PYTHON_DOTENV_DISABLED")
        return env, True
    if not path.is_file():
        print("[OK] Dotenv - no .env file")
        return env, True
    try:
        from dotenv.main import DotEnv

        values = DotEnv(path, encoding="utf-8", override=False).dict()
    except ImportError:
        print("[FAIL] Dotenv - install python-dotenv to read .env.")
        return env, False
    except (OSError, UnicodeError):
        print("[FAIL] Dotenv - make .env readable and save it as UTF-8.")
        return env, False
    print("[OK] Dotenv - .env read with process environment precedence")
    return {**{key: value for key, value in values.items() if value is not None}, **env}, True


def _data_root(env: dict[str, str]) -> Path:
    """Follow the runtime cache resolver's precedence without its mkdir."""
    override = env.get("F1_STRAT_DATA_ROOT")
    if override:
        return Path(override).expanduser().resolve()
    repo = _find_repo_root()
    return repo / "data" if repo is not None else Path.home() / ".f1-strat" / "data"


def _check_space(root: Path) -> None:
    try:
        volume_path = next(path for path in (root, *root.parents) if path.is_dir())
        free = shutil.disk_usage(volume_path).free
        empty = not root.exists() or (root.is_dir() and not any(root.iterdir()))
    except (OSError, StopIteration):
        print("[WARN] Disk space unavailable. Check the drive for F1_STRAT_DATA_ROOT.")
        return
    free_space = f"{free / _GIB:.1f} GiB free on the data volume"
    if empty and free < _MIN_SETUP_FREE_GIB * _GIB:
        print(
            f"[WARN] Disk space - {free_space}. "
            f"Free at least {_MIN_SETUP_FREE_GIB} GiB before first-run setup."
        )
        return
    print(f"[OK] Disk space - {free_space}")


def _nonempty_file(path: Path) -> bool:
    try:
        return path.is_file() and path.stat().st_size > 0
    except OSError:
        return False


def _has_supported_race(raw: Path) -> bool:
    if not raw.is_dir():
        return False
    for race in raw.iterdir():
        if not _nonempty_file(race / "laps.parquet"):
            continue
        try:
            metadata = json.loads((race / "metadata.json").read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        if not isinstance(metadata, dict):
            continue
        year = metadata.get("year")
        if (type(year) is int and year == 2025) or year == "2025":
            return True
    return False


def _check_data(env: dict[str, str]) -> bool:
    try:
        root = _data_root(env)
        missing = [name for name in _REQUIRED_ASSETS if not _nonempty_file(root / name)]
        if not _has_supported_race(root / "raw" / "2025"):
            missing.append("raw/2025/<race>/laps.parquet and valid metadata.json")
    except (OSError, RuntimeError, ValueError):
        print("[FAIL] Data - check that F1_STRAT_DATA_ROOT points to a readable directory.")
        return False
    if env.get("F1_STRAT_DATA_ROOT"):
        print("[INFO] Data root set by F1_STRAT_DATA_ROOT")
    _check_space(root)
    if not missing:
        print("[OK] Data - required local assets present")
        return True
    print("[FAIL] Data - missing or unreadable local assets")
    for name in missing:
        print(f"  {name}")
    print(
        "  Restore these files in F1_STRAT_DATA_ROOT. To fetch them with downloads enabled, "
        "run python -m scripts.download_data in the CLI's Python environment."
    )
    return False


def _check_compute(env: dict[str, str], repair: str) -> bool:
    if not _installed("torch"):
        print("[WARN] Compute - install PyTorch to check CPU/CUDA.")
        return True  # Already reported as a required dependency.
    probe_env = dict(os.environ)
    if "CUDA_VISIBLE_DEVICES" in env:
        probe_env["CUDA_VISIBLE_DEVICES"] = env["CUDA_VISIBLE_DEVICES"]
    try:
        probe = subprocess.run(
            [sys.executable, "-IB", "-c", "import torch; print(int(torch.cuda.is_available()))"],
            env=probe_env,
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            timeout=_CUDA_TIMEOUT,
            check=False,
        )
    except (OSError, subprocess.TimeoutExpired):
        print("[WARN] Compute - CUDA probe unavailable. Check your PyTorch installation.")
        return True
    if probe.returncode != 0:
        print(f"[FAIL] Compute - PyTorch could not start. {repair}")
        return False
    device = "CUDA available" if probe.stdout.strip() == b"1" else "CPU (CUDA unavailable)"
    print(f"[OK] Compute - {device}")
    return True


def _check_lm_studio(host: str) -> None:
    """Check TCP reachability using only numeric loopback addresses."""
    hosts = ("127.0.0.1", "::1") if host.lower() == "localhost" else (host.strip("[]"),)
    try:
        addresses = [ipaddress.ip_address(value) for value in hosts]
    except ValueError:
        addresses = []
    if not addresses or "%" in host or not all(address.is_loopback for address in addresses):
        print("[WARN] LM Studio - probe skipped. Use a loopback LM_STUDIO_HOST for a local check.")
        return

    for address in addresses:
        family = socket.AF_INET if address.version == 4 else socket.AF_INET6
        try:
            with socket.socket(family, socket.SOCK_STREAM) as connection:
                connection.settimeout(_LM_STUDIO_TIMEOUT)
                connection.connect((str(address), _LM_STUDIO_PORT))
        except OSError:
            continue
        print("[OK] LM Studio - loopback port 1234 reachable")
        return
    print("[WARN] LM Studio - loopback port 1234 unreachable. Start the LM Studio server.")


def _check_provider(env: dict[str, str]) -> bool:
    provider = env.get("F1_LLM_PROVIDER")
    if not provider:
        print("[OK] Provider - none configured. Deterministic mode is available.")
        return True
    if provider == "lmstudio":
        _check_lm_studio(env.get("LM_STUDIO_HOST") or "localhost")
        return True
    if provider == "chatgpt":
        print("[OK] ChatGPT selected. Run f1-chatgpt to manage accounts. Access not tested.")
        return True
    if provider == "openai":
        if env.get("OPENAI_API_KEY", "").strip():
            print("[OK] OpenAI - OPENAI_API_KEY present")
            return True
        print("[FAIL] OpenAI - set OPENAI_API_KEY or unset F1_LLM_PROVIDER.")
        return False
    print("[FAIL] Provider - set F1_LLM_PROVIDER to openai, lmstudio or chatgpt, or unset it.")
    return False


def run_doctor(root: Path) -> int:
    """Print readiness results and return 1 if any required check failed."""
    source = (root / ".git").exists() and (root / "pyproject.toml").is_file()
    repair = (
        "Run uv sync in the checkout."
        if source
        else "Reinstall f1-strat-manager with the documented uv tool install command."
    )
    print("F1 StratLab installation check")
    env, dotenv_ok = _effective_env(root / ".env")
    checks = (
        _check_python(),
        _check_layout(root, source),
        _check_dependencies(repair),
        dotenv_ok,
        _check_data(env),
        _check_compute(env, repair),
        _check_provider(env),
    )
    if all(checks):
        print("[OK] Ready")
        return 0
    print("[FAIL] Installation needs attention")
    return 1
