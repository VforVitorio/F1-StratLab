"""Optional Circuit desktop follower. The strategy process never imports its renderer."""

from __future__ import annotations

import json
import os
import subprocess
from enum import Enum
from pathlib import Path


class View3D(Enum):
    """Menu choices for the local camera and its initial livery."""

    OFF = "OFF"
    TEAM = "ON · Team"
    SL26 = "ON · SL26"

    def step(self, delta: int) -> View3D:
        choices = list(View3D)
        return choices[(choices.index(self) + delta) % len(choices)]


def externally_managed() -> bool:
    """The original Circuit shortcut already owns the subscriber it requested."""
    return os.environ.get("F1_ARCADE_EXTERNAL_3D") == "1"


def circuit_root() -> Path:
    """Resolve the separate checkout without depending on the launch directory."""
    override = os.environ.get("F1_CIRCUIT_ROOT")
    return (
        Path(override).expanduser().resolve()
        if override
        else Path(__file__).resolve().parents[3] / "StratLab-Replay"
    )


def _python(root: Path) -> Path:
    return root / ".venv" / ("Scripts/python.exe" if os.name == "nt" else "bin/python")


def preflight(year: int, round_: int) -> str:
    """Check lightweight installation metadata. Circuit verifies the actual assets on load."""
    root = circuit_root()
    if not all(
        path.is_file()
        for path in (_python(root), root / "tools/arcade_3d.py", root / "web/replay.js")
    ):
        return "3D unavailable. Check StratLab-Replay or set F1_CIRCUIT_ROOT."
    try:
        calendar = json.loads((root / f"profiles/calendar-{year}.json").read_bytes())
        event = next((item for item in calendar if item["round"] == round_), None)
        if event and event.get("layout"):
            if event.get("work") == "web/data":
                if (root / "web/data/race.json").is_file() and (
                    root / "web/data/environment.json"
                ).is_file():
                    return ""
            else:
                sessions = root / "data/sessions"
                catalog = json.loads((sessions / "catalog.json").read_bytes())
                if event["id"] in catalog["installed"]:
                    manifest = sessions / "packages" / event["id"] / "manifest.json"
                    if manifest.is_file():
                        return ""
    except (OSError, ValueError, TypeError, KeyError, AttributeError):
        return "3D unavailable. Check the Circuit calendar and catalog."
    return "No 3D circuit installed for this round. Choose another round or turn 3D off."


def start_companion(mode: View3D, port: int) -> subprocess.Popen:
    """Only attach to the stream already owned by this Arcade instance."""
    root = circuit_root()
    args = [
        str(_python(root)),
        "-B",
        "tools/arcade_3d.py",
        "--port",
        str(port),
        "--exit-on-disconnect",
    ]
    if mode is View3D.SL26:
        args.append("--sl26")
    # Circuit needs desktop paths, not the strategy provider's credentials.
    desktop_paths = (
        "SYSTEMROOT",
        "WINDIR",
        "PATH",
        "TEMP",
        "TMP",
        "USERPROFILE",
        "APPDATA",
        "LOCALAPPDATA",
        "PROGRAMDATA",
        "PROGRAMFILES",
        "PROGRAMFILES(X86)",
        "HOME",
    )
    env = {name: os.environ[name] for name in desktop_paths if name in os.environ}
    env["F1_ARCADE_ROOT"] = str(Path(__file__).resolve().parents[2])
    return subprocess.Popen(
        args,
        cwd=root,
        env=env,
        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
    )
