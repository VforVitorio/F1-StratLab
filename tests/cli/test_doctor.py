"""Exercise the launcher diagnostic without a wizard or network access."""

import os
import subprocess
import sys
from pathlib import Path


def test_doctor_reports_missing_dependencies_without_importing_the_wizard(tmp_path: Path) -> None:
    root = Path(__file__).resolve().parents[2]
    env = os.environ.copy()
    data = tmp_path / "missing-data"
    env.update(F1_STRAT_DATA_ROOT=str(data), F1_LLM_PROVIDER="", PYTHON_DOTENV_DISABLED="1")

    completed = subprocess.run(
        [sys.executable, "-IBS", str(root / "scripts" / "f1_cli.py"), "--doctor"],
        cwd=tmp_path,
        env=env,
        capture_output=True,
        text=True,
        timeout=15,
        check=False,
    )

    assert completed.returncode == 1
    assert completed.stderr == ""
    assert "[FAIL] Dependencies" in completed.stdout
    assert "rich" in completed.stdout
    assert "uv sync" in completed.stdout
    assert "[FAIL] Data" in completed.stdout
    assert not data.exists()
