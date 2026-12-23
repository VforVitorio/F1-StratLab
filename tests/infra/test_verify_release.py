"""Exercise the release verifier with disposable Git repositories and wheels."""

import hashlib
import json
import os
import subprocess
import sys
from pathlib import Path
from zipfile import ZipFile

import pytest

SCRIPT = Path(__file__).resolve().parents[2] / ".github/scripts/verify_release.py"
TELEMETRY = "src/telemetry"
SOURCE = f"{TELEMETRY}/backend/api/main.py"
DATA_CACHE = "src/f1_strat_manager/data_cache.py"
PIN = "a" * 40
DATA = f'HF_DATASET_REPO_ID: str = "owner/dataset"\nHF_DATASET_REVISION: str = "{PIN}"\n'
VERSION = "1.2.3"
NAME = "f1-strat-manager"
TAG = f"v{VERSION}"


def _git(root: Path, *args: str) -> str:
    return subprocess.check_output(
        [
            "git",
            "-C",
            str(root),
            "-c",
            "user.name=Release Fixture",
            "-c",
            "user.email=release@example.test",
            "-c",
            "commit.gpgsign=false",
            "-c",
            "tag.gpgsign=false",
            "-c",
            "core.autocrlf=false",
            "-c",
            f"core.hooksPath={root / 'no-hooks'}",
            *args,
        ],
        text=True,
    ).strip()


def _write(root: Path, path: str, content: str) -> None:
    file = root / path
    file.parent.mkdir(parents=True, exist_ok=True)
    file.write_bytes(content.encode())


@pytest.fixture
def release_repo(tmp_path: Path) -> Path:
    root = tmp_path
    telemetry = root / TELEMETRY
    telemetry.mkdir(parents=True)
    _git(telemetry, "init", "-q")
    _write(root, SOURCE, "value = 1\n")
    _write(telemetry, "node_modules/excluded.py", "value = 2\n")
    _write(telemetry, ".hidden/excluded.py", "value = 3\n")
    _git(telemetry, "add", ".")
    _git(telemetry, "commit", "-qm", "Telemetry fixture")
    telemetry_commit = _git(telemetry, "rev-parse", "HEAD")

    _git(root, "init", "-q")
    _git(root, "config", "core.autocrlf", "false")
    _git(telemetry, "config", "core.autocrlf", "false")
    _write(
        root,
        "pyproject.toml",
        f'[project]\nname = "{NAME}"\nversion = "{VERSION}"\n'
        '[tool.setuptools.packages.find]\ninclude = ["src*"]\nexclude = ["*node_modules*"]\n',
    )
    _write(root, DATA_CACHE, DATA)
    _write(root, "data/mc_measured_v1.json", "{}")
    _git(root, "add", "pyproject.toml", DATA_CACHE, "data/mc_measured_v1.json")
    _git(root, "update-index", "--add", "--cacheinfo", f"160000,{telemetry_commit},{TELEMETRY}")
    _git(root, "commit", "-qm", "Release fixture")
    _git(root, "tag", "-am", "Fixture release", TAG)
    return root


def _verify(root: Path, *args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, "-B", str(SCRIPT), "--tag", TAG, *args],
        cwd=root,
        capture_output=True,
        text=True,
    )


def _wheel(
    root: Path,
    *,
    name: str = NAME,
    version: str = VERSION,
    data: str = DATA,
    tables: str | None = "{}",
    source: str = "value = 1\n",
) -> Path:
    path = root / "example.whl"
    with ZipFile(path, "w") as archive:
        archive.writestr(
            "f1_strat_manager-1.2.3.dist-info/METADATA", f"Name: {name}\nVersion: {version}\n"
        )
        archive.writestr(DATA_CACHE, data)
        if tables is not None:
            archive.writestr(
                "f1_strat_manager-1.2.3.data/data/share/f1-strat-manager/mc_measured_v1.json",
                tables,
            )
        archive.writestr(SOURCE, source)
    return path


def test_annotated_release_tag_and_manifest(release_repo: Path) -> None:
    assert _git(release_repo, "cat-file", "-t", f"refs/tags/{TAG}") == "tag"
    preflight = _verify(release_repo)
    assert preflight.returncode == 0, preflight.stderr

    wheel = _wheel(release_repo)
    manifest = release_repo / "release-artifacts.json"
    result = _verify(release_repo, "--wheel", str(wheel), "--manifest", str(manifest))
    assert result.returncode == 0, result.stderr
    assert json.loads(manifest.read_text("utf-8")) == {
        "tag": TAG,
        "version": VERSION,
        "source_commit": _git(release_repo, "rev-parse", "HEAD"),
        "telemetry_commit": _git(release_repo / TELEMETRY, "rev-parse", "HEAD"),
        "hf_dataset_repo_id": "owner/dataset",
        "hf_dataset_revision": PIN,
        "wheel": {"filename": wheel.name, "sha256": hashlib.sha256(wheel.read_bytes()).hexdigest()},
    }


@pytest.mark.parametrize(
    ("wheel_changes", "message"),
    [
        ({"name": "other-project"}, "Wheel METADATA Name differs"),
        ({"version": "9.9.9"}, "Wheel METADATA Version differs"),
        ({"data": DATA.replace(PIN, "b" * 40)}, "Wheel Hugging Face dataset pin differs"),
        ({"tables": None}, "Wheel Monte Carlo measurements"),
        ({"tables": "[]"}, "Wheel Monte Carlo measurements"),
        ({"source": "value = 2\n"}, "Wheel Telemetry source differs"),
        ({"source": "value = 1\r\n"}, "Wheel Telemetry source differs"),
    ],
)
def test_wheel_mismatch_blocks_manifest(
    release_repo: Path, wheel_changes: dict[str, str], message: str
) -> None:
    wheel = _wheel(release_repo, **wheel_changes)
    manifest = release_repo / "release-artifacts.json"
    result = _verify(release_repo, "--wheel", str(wheel), "--manifest", str(manifest))
    assert result.returncode == 1
    assert message in result.stderr
    assert not manifest.exists()


def test_crlf_wheel_requires_matching_windows_checkout(release_repo: Path) -> None:
    source = "value = 1\r\n"
    _git(release_repo / TELEMETRY, "config", "core.autocrlf", "true")
    _write(release_repo, SOURCE, source)
    wheel = _wheel(release_repo, source=source)
    manifest = release_repo / "release-artifacts.json"
    result = _verify(release_repo, "--wheel", str(wheel), "--manifest", str(manifest))
    if os.name == "nt":
        assert result.returncode == 0, result.stderr
        assert manifest.is_file()
    else:
        assert result.returncode == 1
        assert "Wheel Telemetry source differs" in result.stderr
        assert not manifest.exists()


@pytest.mark.parametrize(
    ("relative_repo", "message"),
    [(".", "but HEAD is"), (TELEMETRY, "differs from gitlink")],
)
def test_wrong_checkout_fails_preflight(
    release_repo: Path, relative_repo: str, message: str
) -> None:
    _git(release_repo / relative_repo, "commit", "--allow-empty", "-qm", "Wrong commit")
    result = _verify(release_repo)
    assert result.returncode == 1
    assert message in result.stderr


@pytest.mark.parametrize("path, staged", [(DATA_CACHE, False), (DATA_CACHE, True), (SOURCE, False)])
def test_uncommitted_source_fails_preflight(release_repo: Path, path: str, staged: bool) -> None:
    with (release_repo / path).open("ab") as source:
        source.write(b"\nextra = True\n")
    if staged:
        _git(release_repo, "add", DATA_CACHE)
    result = _verify(release_repo)
    assert result.returncode == 1
    assert "Tracked files differ" in result.stderr


def test_moving_dataset_revision_fails_preflight(release_repo: Path) -> None:
    _write(release_repo, DATA_CACHE, DATA.replace(PIN, "main"))
    result = _verify(release_repo)
    assert result.returncode == 1
    assert "HF_DATASET_REVISION must be a full lowercase commit SHA" in result.stderr
