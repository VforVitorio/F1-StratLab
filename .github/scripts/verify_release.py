"""Verify release provenance before building and before publishing the wheel."""

from __future__ import annotations

import argparse
import ast
import hashlib
import json
import os
import re
import subprocess
import tomllib
from email.parser import BytesParser
from fnmatch import fnmatchcase
from pathlib import Path, PurePosixPath
from zipfile import BadZipFile, ZipFile

TELEMETRY = "src/telemetry"
DATA_CACHE = "src/f1_strat_manager/data_cache.py"
HF_CONSTANTS = ("HF_DATASET_REPO_ID", "HF_DATASET_REVISION")


def _git(root: Path, *args: str) -> bytes:
    result = subprocess.run(
        ["git", "--no-replace-objects", "-C", str(root), *args], capture_output=True
    )
    if result.returncode:
        message = result.stderr.decode(errors="replace").strip()
        raise ValueError(f"git {' '.join(args)} failed. {message}")
    return result.stdout


def _dataset_pin(source: bytes) -> dict[str, str]:
    values = {}
    for node in ast.parse(source, filename=DATA_CACHE).body:
        if isinstance(node, ast.AnnAssign):
            targets = [node.target]
        elif isinstance(node, ast.Assign):
            targets = node.targets
        else:
            continue
        for target in targets:
            if not isinstance(target, ast.Name) or target.id not in HF_CONSTANTS:
                continue
            value = node.value
            if (
                target.id in values
                or not isinstance(value, ast.Constant)
                or not isinstance(value.value, str)
                or not value.value
            ):
                raise ValueError(f"{target.id} must have one nonempty string literal")
            values[target.id] = value.value
    if values.keys() != set(HF_CONSTANTS):
        raise ValueError("Missing Hugging Face dataset constants")
    if not re.fullmatch(r"[0-9a-f]{40}", values["HF_DATASET_REVISION"]):
        raise ValueError("HF_DATASET_REVISION must be a full lowercase commit SHA")
    return values


def _checkout(root: Path, tag: str) -> tuple[dict[str, str], dict]:
    tag = tag.removeprefix("refs/tags/")
    if not re.fullmatch(r"v[0-9]+\.[0-9]+\.[0-9]+", tag):
        raise ValueError("Release tag must have the form vX.Y.Z")
    ref = f"refs/tags/{tag}"
    tag_object = _git(root, "show-ref", "--verify", "--hash", ref).decode().strip()
    commit = _git(root, "rev-parse", "--verify", f"{tag_object}^{{commit}}").decode().strip()
    head = _git(root, "rev-parse", "--verify", "HEAD").decode().strip()
    if commit != head:
        raise ValueError(f"{ref} resolves to {commit}, but HEAD is {head}")

    project = tomllib.loads(_git(root, "show", f"{commit}:pyproject.toml").decode())
    version = project["project"]["version"]
    checkout_version = tomllib.loads((root / "pyproject.toml").read_text("utf-8"))["project"][
        "version"
    ]
    if version != tag[1:] or checkout_version != version:
        raise ValueError("pyproject.toml version must match the release tag")
    pin = _dataset_pin(_git(root, "show", f"{commit}:{DATA_CACHE}"))
    if _dataset_pin((root / DATA_CACHE).read_bytes()) != pin:
        raise ValueError("Checkout Hugging Face dataset pin differs from the release commit")

    gitlink = _git(root, "ls-tree", commit, "--", TELEMETRY).decode().split()
    if gitlink[:2] != ["160000", "commit"]:
        raise ValueError(f"Missing Telemetry gitlink at {commit}")
    telemetry_commit = gitlink[2]
    telemetry_head = _git(root / TELEMETRY, "rev-parse", "--verify", "HEAD").decode().strip()
    if telemetry_head != telemetry_commit:
        raise ValueError(f"Telemetry HEAD {telemetry_head} differs from gitlink {telemetry_commit}")
    for checkout in (root, root / TELEMETRY):
        if _git(checkout, "diff", "--name-only", "--ignore-submodules=dirty", "HEAD", "--"):
            raise ValueError(f"Tracked files differ from the tagged checkout in {checkout}")
    return {
        "tag": tag,
        "version": version,
        "source_commit": commit,
        "telemetry_commit": telemetry_commit,
        "hf_dataset_repo_id": pin["HF_DATASET_REPO_ID"],
        "hf_dataset_revision": pin["HF_DATASET_REVISION"],
    }, project


def _telemetry_sources(root: Path, commit: str, package_find: dict) -> set[str]:
    paths = _git(root / TELEMETRY, "ls-tree", "-r", "--name-only", "-z", commit)
    sources = set()
    for entry in paths.decode().split("\0"):
        path = PurePosixPath(TELEMETRY, entry)
        # Setuptools discovers namespace packages, skipping directories with dots.
        if path.suffix != ".py" or any("." in part for part in path.parent.parts):
            continue
        package = ".".join(path.parent.parts)
        if any(fnmatchcase(package, rule) for rule in package_find.get("exclude", [])):
            continue
        if any(fnmatchcase(package, rule) for rule in package_find.get("include", ["*"])):
            sources.add(path.as_posix())
    return sources


def _verify_wheel(root: Path, wheel: ZipFile, release: dict[str, str], project: dict) -> None:
    entries = wheel.namelist()
    names = set(entries)
    if len(names) != len(entries):
        raise ValueError("Wheel contains duplicate paths")
    metadata = [name for name in names if re.fullmatch(r"[^/]+\.dist-info/METADATA", name)]
    if len(metadata) != 1:
        raise ValueError("Wheel must contain exactly one .dist-info/METADATA")
    headers = BytesParser().parsebytes(wheel.read(metadata[0]), headersonly=True)
    if headers.get_all("Name") != [project["project"]["name"]]:
        raise ValueError("Wheel METADATA Name differs from the release project name")
    if headers.get_all("Version") != [release["version"]]:
        raise ValueError("Wheel METADATA Version differs from the release version")
    expected_pin = {
        "HF_DATASET_REPO_ID": release["hf_dataset_repo_id"],
        "HF_DATASET_REVISION": release["hf_dataset_revision"],
    }
    if _dataset_pin(wheel.read(DATA_CACHE)) != expected_pin:
        raise ValueError("Wheel Hugging Face dataset pin differs from the release commit")

    package = metadata[0].removesuffix(".dist-info/METADATA")
    tables = f"{package}.data/data/share/f1-strat-manager/mc_measured_v1.json"
    if (
        tables not in names
        or wheel.read(tables) != (root / "data/mc_measured_v1.json").read_bytes()
    ):
        raise ValueError("Wheel Monte Carlo measurements missing or different from the checkout")

    commit = release["telemetry_commit"]
    expected = _telemetry_sources(root, commit, project["tool"]["setuptools"]["packages"]["find"])
    actual = {name for name in names if name.startswith(f"{TELEMETRY}/") and name.endswith(".py")}
    if not expected or actual != expected:
        missing, extra = sorted(expected - actual), sorted(actual - expected)
        raise ValueError(f"Wheel Telemetry Python paths differ. Missing: {missing}. Extra: {extra}")
    for name in sorted(expected):
        relative = name.removeprefix(f"{TELEMETRY}/")
        source = _git(root / TELEMETRY, "cat-file", "blob", f"{commit}:{relative}")
        packaged = wheel.read(name)
        if packaged == source:
            continue
        # Windows checkouts can expand LF to CRLF before setuptools reads the files.
        if (
            os.name == "nt"
            and packaged.replace(b"\r\n", b"\n") == source
            and packaged == (root / name).read_bytes()
        ):
            continue
        raise ValueError(f"Wheel Telemetry source differs from the gitlink: {name}")


def main() -> None:
    """Run the checkout checks and optionally record the verified wheel digest."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--tag", required=True)
    parser.add_argument("--wheel", type=Path)
    parser.add_argument("--manifest", type=Path)
    args = parser.parse_args()
    if (args.wheel is None) != (args.manifest is None):
        parser.error("--wheel and --manifest must be supplied together")

    root = Path.cwd()
    try:
        release, project = _checkout(root, args.tag)
        if args.wheel is not None:
            with args.wheel.open("rb") as artifact:
                with ZipFile(artifact) as wheel:
                    _verify_wheel(root, wheel, release, project)
                artifact.seek(0)
                digest = hashlib.file_digest(artifact, "sha256").hexdigest()
            manifest = {**release, "wheel": {"filename": args.wheel.name, "sha256": digest}}
            args.manifest.write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
    except (ValueError, KeyError, OSError, SyntaxError, BadZipFile) as exc:
        parser.exit(1, f"Release verification failed. {exc}\n")
    print(f"Verified release {release['tag']} at {release['source_commit']}")


if __name__ == "__main__":
    main()
