"""Exercise the protection payload and rollback paths in setup-github.sh."""

from __future__ import annotations

import json
import shlex
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
SCRIPT = ROOT / "scripts" / "setup-github.sh"
GIT_BASH = Path("C:/Program Files/Git/bin/bash.exe")
BASH = str(GIT_BASH) if GIT_BASH.is_file() else shutil.which("bash")
pytestmark = pytest.mark.skipif(BASH is None, reason="Bash is required for the setup script")


def _function_source(tmp_path: Path) -> str:
    text = SCRIPT.read_text(encoding="utf-8")
    start = text.index("required_contexts() {")
    end = text.index("tmp=$(mktemp", start)
    source = tmp_path / "setup-functions.sh"
    source.write_bytes(text[start:end].encode("utf-8"))
    return source.name


def _run_shell(tmp_path: Path, shell: str, env: dict[str, str] | None = None):
    python_path = Path(sys.executable).as_posix()
    if sys.platform == "win32":
        python_path = f"/{python_path[0].lower()}{python_path[2:]}"
    variables = {
        "PYTHON": python_path,
        "REPO": "VforVitorio/F1-StratLab",
        "FUNCTIONS_FILE": _function_source(tmp_path),
    }
    if env:
        variables.update(env)
    exports = "\n".join(f"export {name}={shlex.quote(value)}" for name, value in variables.items())
    return subprocess.run(
        [
            BASH or "bash",
            "-c",
            exports
            + '\ngh() { echo "Unexpected GitHub command" >&2; return 2; }'
            + '\nsource "$FUNCTIONS_FILE"\n'
            + shell,
        ],
        cwd=tmp_path,
        check=False,
        capture_output=True,
        text=True,
        timeout=45,
    )


@pytest.mark.parametrize("branch", ("dev", "main"))
def test_protection_payload_preserves_existing_rules_and_adds_branch_checks(
    tmp_path: Path, branch: str
) -> None:
    existing = {
        "required_status_checks": {"strict": False, "contexts": [f"test-{branch}"]},
        "enforce_admins": {"enabled": False},
        "required_pull_request_reviews": {
            "required_approving_review_count": 1,
            "dismiss_stale_reviews": True,
            "dismissal_restrictions": {
                "users": [{"login": "reviewer", "url": "https://api.github.com/users/reviewer"}],
                "teams": [
                    {"slug": "maintainers", "url": "https://api.github.com/teams/maintainers"}
                ],
                "apps": [],
            },
        },
        "required_signatures": {"enabled": True},
        "required_conversation_resolution": {"enabled": False},
        "restrictions": {
            "users": [{"login": "owner", "url": "https://api.github.com/users/owner"}],
            "teams": [{"slug": "maintainers", "url": "https://api.github.com/teams/maintainers"}],
            "apps": [],
        },
        "allow_force_pushes": {"enabled": True},
        "allow_deletions": {"enabled": False},
    }
    source = tmp_path / "protection.json"
    source.write_text(json.dumps(existing), encoding="utf-8")
    source_relative = source.relative_to(tmp_path).as_posix()

    apply = _run_shell(
        tmp_path,
        f'build_protection_payload apply {branch} "$PROTECTION_FILE"',
        {"PROTECTION_FILE": source_relative},
    )
    restore = _run_shell(
        tmp_path,
        f'build_protection_payload restore {branch} "$PROTECTION_FILE"',
        {"PROTECTION_FILE": source_relative},
    )

    assert apply.returncode == 0, apply.stderr
    applied = json.loads(apply.stdout)
    assert applied["enforce_admins"] is True
    assert applied["allow_force_pushes"] is False
    assert "required_signatures" not in applied
    assert applied["required_conversation_resolution"] is False
    assert applied["required_status_checks"]["strict"] is True
    assert set(applied["required_status_checks"]["contexts"]) == (
        {f"test-{branch}"} | {f"{name}-{branch}" for name in ("lint", "typecheck")}
    )
    assert "checks" not in applied["required_status_checks"]
    assert applied["required_pull_request_reviews"]["required_approving_review_count"] == 1
    assert applied["required_pull_request_reviews"]["require_code_owner_reviews"] is False
    assert applied["required_pull_request_reviews"]["require_last_push_approval"] is False
    assert applied["required_pull_request_reviews"]["dismissal_restrictions"]["users"] == [
        "reviewer"
    ]
    assert applied["restrictions"]["users"] == ["owner"]

    assert restore.returncode == 0, restore.stderr
    restored = json.loads(restore.stdout)
    assert restored["enforce_admins"] is False
    assert restored["allow_force_pushes"] is True
    assert "required_signatures" not in restored
    assert restored["required_conversation_resolution"] is False
    assert restored["required_status_checks"] == {
        "strict": False,
        "contexts": [f"test-{branch}"],
    }


def test_required_context_rejects_a_foreign_app(tmp_path: Path) -> None:
    source = tmp_path / "protection.json"
    source.write_text(
        json.dumps(
            {
                "required_status_checks": {
                    "contexts": [],
                    "checks": [{"context": "test-dev", "app_id": 1}],
                }
            }
        ),
        encoding="utf-8",
    )

    result = _run_shell(
        tmp_path,
        'build_protection_payload apply dev "$PROTECTION_FILE"',
        {"PROTECTION_FILE": source.relative_to(tmp_path).as_posix()},
    )

    assert result.returncode != 0
    assert "to a different app" in result.stderr


def test_explicit_any_app_legacy_check_requires_manual_review(tmp_path: Path) -> None:
    source = tmp_path / "protection.json"
    source.write_text(
        json.dumps(
            {
                "required_status_checks": {
                    "contexts": [],
                    "checks": [{"context": "legacy-check", "app_id": -1}],
                }
            }
        ),
        encoding="utf-8",
    )

    result = _run_shell(
        tmp_path,
        'build_protection_payload apply dev "$PROTECTION_FILE"',
        {"PROTECTION_FILE": source.relative_to(tmp_path).as_posix()},
    )

    assert result.returncode != 0
    assert "unmanaged required contexts" in result.stderr


@pytest.mark.parametrize("app_id", (None, 15368))
def test_legacy_check_sources_survive_as_contexts(tmp_path: Path, app_id: int | None) -> None:
    source = tmp_path / "protection.json"
    source.write_text(
        json.dumps(
            {
                "required_status_checks": {
                    "strict": False,
                    "contexts": [],
                    "checks": [{"context": "test-dev", "app_id": app_id}],
                }
            }
        ),
        encoding="utf-8",
    )
    env = {"PROTECTION_FILE": source.relative_to(tmp_path).as_posix()}
    result = _run_shell(
        tmp_path,
        'build_protection_payload apply dev "$PROTECTION_FILE"',
        env,
    )
    restored = _run_shell(
        tmp_path,
        'build_protection_payload restore dev "$PROTECTION_FILE"',
        env,
    )

    assert result.returncode == 0, result.stderr
    applied = json.loads(result.stdout)["required_status_checks"]
    assert "test-dev" in applied["contexts"]
    assert "checks" not in applied

    assert restored.returncode == 0, restored.stderr
    restored_checks = json.loads(restored.stdout)["required_status_checks"]
    assert restored_checks == {"strict": False, "contexts": ["test-dev"]}


def _prepare_protection_input(tmp_path: Path, original: dict, *branches: str) -> None:
    for branch in branches:
        source = tmp_path / f"{branch}.json"
        source.write_text(json.dumps(original), encoding="utf-8")
        (tmp_path / f"{branch}.existed").write_text(
            "true" if original else "false", encoding="utf-8"
        )
    result = _run_shell(
        tmp_path,
        "for branch in $BRANCHES; do\n"
        '  build_protection_payload apply "$branch" "$branch.json" > "$branch.payload" || exit\n'
        "done",
        {"BRANCHES": " ".join(branches)},
    )
    assert result.returncode == 0, result.stderr


def _protection_fixture() -> dict[str, object]:
    return {
        "required_status_checks": None,
        "enforce_admins": {"enabled": False},
        "required_pull_request_reviews": None,
        "required_signatures": {"enabled": False},
        "required_conversation_resolution": {"enabled": False},
        "restrictions": None,
        "allow_force_pushes": {"enabled": True},
        "allow_deletions": {"enabled": False},
    }


def _api_protection_response(payload: dict[str, object]) -> dict[str, object]:
    response = dict(payload)
    if response["required_status_checks"]:
        response["required_status_checks"] = {
            **response["required_status_checks"],
            "checks": [
                {"context": context, "app_id": 15368}
                for context in response["required_status_checks"]["contexts"]
            ],
        }
    for key in (
        "enforce_admins",
        "required_conversation_resolution",
        "required_linear_history",
        "allow_force_pushes",
        "allow_deletions",
        "block_creations",
        "lock_branch",
        "allow_fork_syncing",
    ):
        response[key] = {"enabled": response[key]}
    return response


def _assert_restored_payload(tmp_path: Path, branch: str) -> None:
    payload = json.loads((tmp_path / f"{branch}-restored.json").read_text(encoding="utf-8"))
    assert payload["enforce_admins"] is False
    assert payload["allow_force_pushes"] is True
    assert payload["required_status_checks"] is None
    assert payload["required_pull_request_reviews"] is None


def _applied_api_state(tmp_path: Path, branch: str) -> None:
    payload = json.loads((tmp_path / f"{branch}.payload").read_text(encoding="utf-8"))
    original = json.loads((tmp_path / f"{branch}.json").read_text(encoding="utf-8"))
    response = _api_protection_response(payload)
    if "required_signatures" in original:
        response["required_signatures"] = original["required_signatures"]
    (tmp_path / f"{branch}.applied-api.json").write_text(json.dumps(response), encoding="utf-8")


@pytest.mark.parametrize("applied", (False, True))
def test_protection_readback_compares_actual_state_to_required_payload(
    tmp_path: Path, applied: bool
) -> None:
    original = _protection_fixture()
    _prepare_protection_input(tmp_path, original, "dev")
    _applied_api_state(tmp_path, "dev")
    current_state = tmp_path / "dev.applied-api.json" if applied else tmp_path / "dev.json"

    shell = r"""
tmp="$tmp"
gh() {
  cat "$CURRENT_STATE"
}
if verify_protection dev; then
  echo matched
else
  echo rejected
fi
"""
    result = _run_shell(
        tmp_path,
        shell,
        {
            "tmp": ".",
            "CURRENT_STATE": current_state.relative_to(tmp_path).as_posix(),
        },
    )

    assert result.returncode == 0, result.stderr
    assert result.stdout.strip() == ("matched" if applied else "rejected")


def test_protection_readback_rejects_a_required_check_from_another_app(
    tmp_path: Path,
) -> None:
    original = _protection_fixture()
    _prepare_protection_input(tmp_path, original, "dev")
    payload = json.loads((tmp_path / "dev.payload").read_text(encoding="utf-8"))
    response = _api_protection_response(payload)
    for check in response["required_status_checks"]["checks"]:
        if check["context"] == "test-dev":
            check["app_id"] = 1
    current = tmp_path / "dev-current.json"
    current.write_text(json.dumps(response), encoding="utf-8")
    shell = r"""
tmp="$tmp"
gh() { cat "$CURRENT"; }
if verify_protection dev; then echo accepted; else echo rejected; fi
"""
    result = _run_shell(
        tmp_path,
        shell,
        {
            "tmp": ".",
            "CURRENT": current.relative_to(tmp_path).as_posix(),
        },
    )

    assert result.returncode == 0, result.stderr
    assert result.stdout.strip() == "rejected"


@pytest.mark.parametrize("main_applied_before_error", (False, True))
def test_main_update_failure_restores_both_branches(
    tmp_path: Path, main_applied_before_error: bool
) -> None:
    original = _protection_fixture()
    _prepare_protection_input(tmp_path, original, "dev", "main")
    for branch in ("dev", "main"):
        _applied_api_state(tmp_path, branch)
    dev_state = tmp_path / "dev-current.json"
    main_state = tmp_path / "main-current.json"
    dev_state.write_text(json.dumps(original), encoding="utf-8")
    main_state.write_text(json.dumps(original), encoding="utf-8")

    shell = r"""
tmp="$tmp"
dev_put_count=0
main_put_count=0
gh() {
  printf '%s\n' "$*" >> "$CALL_LOG"
  if [[ "$*" == *"branches/dev/protection"* ]]; then
    if [[ "$*" == *"-X PUT"* ]]; then
      dev_put_count=$((dev_put_count + 1))
      if [ "$dev_put_count" = 1 ]; then
        cp "$tmp/dev.applied-api.json" "$DEV_STATE"
      else
        cat > "$tmp/dev-restored.json"
        cp "$tmp/dev.json" "$DEV_STATE"
      fi
      return 0
    fi
    cat "$DEV_STATE"
    return 0
  fi
  if [[ "$*" == *"branches/main/protection"* ]]; then
    if [[ "$*" == *"-X PUT"* ]]; then
      main_put_count=$((main_put_count + 1))
      if [ "$main_put_count" = 1 ]; then
        cat >/dev/null
        if [ "$APPLY_MAIN_BEFORE_ERROR" = true ]; then cp "$tmp/main.applied-api.json" "$MAIN_STATE"; fi
        return 1
      fi
      cat > "$tmp/main-restored.json"
      cp "$tmp/main.json" "$MAIN_STATE"
      return 0
    fi
    cat "$MAIN_STATE"
    return 0
  fi
  echo "Unexpected GitHub command: $*" >&2
  return 2
}
if apply_branch_protection; then
  echo "Expected the main update to fail." >&2
  exit 1
fi
"""
    call_log = tmp_path / "calls.txt"
    result = _run_shell(
        tmp_path,
        shell,
        {
            "tmp": ".",
            "CALL_LOG": call_log.relative_to(tmp_path).as_posix(),
            "DEV_STATE": dev_state.relative_to(tmp_path).as_posix(),
            "MAIN_STATE": main_state.relative_to(tmp_path).as_posix(),
            "APPLY_MAIN_BEFORE_ERROR": str(main_applied_before_error).lower(),
        },
    )

    assert result.returncode == 0, result.stderr
    assert json.loads(dev_state.read_text(encoding="utf-8")) == original
    assert json.loads(main_state.read_text(encoding="utf-8")) == original
    calls = call_log.read_text(encoding="utf-8").splitlines()
    writes = [call for call in calls if "-X PUT" in call or "-X DELETE" in call]
    written_branches = [call.split("/branches/")[1].split("/")[0] for call in writes]
    expected = (
        ["dev", "main", "main", "dev"] if main_applied_before_error else ["dev", "main", "dev"]
    )
    assert written_branches == expected
    _assert_restored_payload(tmp_path, "dev")
    if main_applied_before_error:
        _assert_restored_payload(tmp_path, "main")


@pytest.mark.parametrize("dev_applied_before_error", (False, True))
def test_dev_update_failure_stops_before_main_and_restores_dev(
    tmp_path: Path, dev_applied_before_error: bool
) -> None:
    original = _protection_fixture()
    _prepare_protection_input(tmp_path, original, "dev", "main")
    for branch in ("dev", "main"):
        _applied_api_state(tmp_path, branch)
    dev_state = tmp_path / "dev-current.json"
    dev_state.write_text(json.dumps(original), encoding="utf-8")

    shell = r"""
tmp="$tmp"
dev_put_count=0
gh() {
  printf '%s\n' "$*" >> "$CALL_LOG"
  if [[ "$*" == *"branches/dev/protection"* ]]; then
    if [[ "$*" == *"-X PUT"* ]]; then
      dev_put_count=$((dev_put_count + 1))
      if [ "$dev_put_count" = 1 ]; then
        cat >/dev/null
        if [ "$APPLY_DEV_BEFORE_ERROR" = true ]; then cp "$tmp/dev.applied-api.json" "$DEV_STATE"; fi
        return 1
      fi
      cat > "$tmp/dev-restored.json"
      cp "$tmp/dev.json" "$DEV_STATE"
      return 0
    fi
    cat "$DEV_STATE"
    return 0
  fi
  echo "Main must not be touched after a failed dev update." >&2
  return 2
}
if apply_branch_protection; then
  echo "Expected the dev update to fail." >&2
  exit 1
fi
"""
    call_log = tmp_path / "calls.txt"
    result = _run_shell(
        tmp_path,
        shell,
        {
            "tmp": ".",
            "CALL_LOG": call_log.relative_to(tmp_path).as_posix(),
            "DEV_STATE": dev_state.relative_to(tmp_path).as_posix(),
            "APPLY_DEV_BEFORE_ERROR": str(dev_applied_before_error).lower(),
        },
    )

    assert result.returncode == 0, result.stderr
    assert json.loads(dev_state.read_text(encoding="utf-8")) == original
    calls = call_log.read_text(encoding="utf-8").splitlines()
    assert all("branches/main/protection" not in call for call in calls)
    writes = [call for call in calls if "-X PUT" in call or "-X DELETE" in call]
    assert len(writes) == (2 if dev_applied_before_error else 1)
    if dev_applied_before_error:
        _assert_restored_payload(tmp_path, "dev")


def test_rollback_refuses_to_overwrite_a_changed_required_check_source(
    tmp_path: Path,
) -> None:
    original = _protection_fixture()
    contexts = ["test-dev", "lint-dev", "typecheck-dev"]
    original["required_status_checks"] = {
        "strict": True,
        "contexts": contexts,
        "checks": [{"context": context, "app_id": 15368} for context in contexts],
    }
    _prepare_protection_input(tmp_path, original, "dev")
    changed = json.loads(json.dumps(original))
    changed["required_status_checks"]["checks"][0]["app_id"] = 1
    current = tmp_path / "dev-current.json"
    current.write_text(json.dumps(changed), encoding="utf-8")
    calls = tmp_path / "calls.txt"
    shell = r"""
tmp="$tmp"
gh() {
  printf '%s\n' "$*" >> "$CALL_LOG"
  if [[ "$*" == *"branches/dev/protection"* && "$*" != *"-X PUT"* ]]; then
    cat "$CURRENT"
    return 0
  fi
  echo "Rollback must not overwrite the changed check source." >&2
  return 2
}
if restore_branch dev; then
  echo "Expected rollback to stop at the concurrent source change." >&2
  exit 1
fi
"""
    result = _run_shell(
        tmp_path,
        shell,
        {
            "tmp": ".",
            "CALL_LOG": calls.relative_to(tmp_path).as_posix(),
            "CURRENT": current.relative_to(tmp_path).as_posix(),
        },
    )

    assert result.returncode == 0, result.stderr
    assert all(
        "-X PUT" not in call and "-X DELETE" not in call
        for call in calls.read_text(encoding="utf-8").splitlines()
    )
    assert (
        json.loads(current.read_text(encoding="utf-8"))["required_status_checks"]["checks"][0][
            "app_id"
        ]
        == 1
    )


@pytest.mark.parametrize("changed_field", ("allow_force_pushes", "required_signatures"))
def test_concurrent_protection_change_stops_before_writing(
    tmp_path: Path, changed_field: str
) -> None:
    original = _protection_fixture()
    _prepare_protection_input(tmp_path, original, "dev", "main")
    changed = dict(original)
    changed[changed_field] = {
        "enabled": not original[changed_field]["enabled"]  # type: ignore[index]
    }
    dev_state = tmp_path / "dev-current.json"
    dev_state.write_text(json.dumps(changed), encoding="utf-8")
    call_log = tmp_path / "calls.txt"
    shell = r"""
tmp="$tmp"
gh() {
  printf '%s\n' "$*" >> "$CALL_LOG"
  if [[ "$*" == *"branches/dev/protection"* ]]; then cat "$DEV_STATE"; return 0; fi
  echo "No write is expected after a concurrent change." >&2
  return 2
}
if apply_branch_protection; then
  echo "Expected a changed protection to stop the update." >&2
  exit 1
fi
"""
    result = _run_shell(
        tmp_path,
        shell,
        {
            "tmp": ".",
            "CALL_LOG": call_log.relative_to(tmp_path).as_posix(),
            "DEV_STATE": dev_state.relative_to(tmp_path).as_posix(),
        },
    )

    assert result.returncode == 0, result.stderr
    calls = call_log.read_text(encoding="utf-8").splitlines()
    assert all("-X PUT" not in call and "-X DELETE" not in call for call in calls)
    assert json.loads(dev_state.read_text(encoding="utf-8")) == changed


def test_concurrent_check_source_change_stops_before_writing(tmp_path: Path) -> None:
    original = _protection_fixture()
    original["required_status_checks"] = {
        "strict": False,
        "contexts": ["test-dev"],
        "checks": [{"context": "test-dev", "app_id": 15368}],
    }
    _prepare_protection_input(tmp_path, original, "dev")
    changed = {
        **original,
        "required_status_checks": {
            **original["required_status_checks"],
            "checks": [{"context": "test-dev", "app_id": None}],
        },
    }
    current = tmp_path / "dev-current.json"
    current.write_text(json.dumps(changed), encoding="utf-8")
    calls = tmp_path / "calls.txt"
    shell = r"""
tmp="$tmp"
gh() {
  printf '%s\n' "$*" >> "$CALL_LOG"
  if [[ "$*" == *"branches/dev/protection"* ]]; then cat "$CURRENT"; return 0; fi
  echo "No write is expected after a check-source change." >&2
  return 2
}
if apply_branch_protection; then
  echo "Expected a changed check source to stop the update." >&2
  exit 1
fi
"""
    result = _run_shell(
        tmp_path,
        shell,
        {
            "tmp": ".",
            "CALL_LOG": calls.relative_to(tmp_path).as_posix(),
            "CURRENT": current.relative_to(tmp_path).as_posix(),
        },
    )

    assert result.returncode == 0, result.stderr
    assert all(
        "-X PUT" not in call and "-X DELETE" not in call
        for call in calls.read_text(encoding="utf-8").splitlines()
    )


@pytest.mark.parametrize(
    ("mode", "expected_existed", "expected_file"),
    [
        ("ok", "true", {"required_status_checks": None}),
        ("not_found", "false", {}),
    ],
)
def test_protection_reader_recognizes_only_expected_absence(
    tmp_path: Path,
    mode: str,
    expected_existed: str,
    expected_file: dict[str, object],
) -> None:
    result_file = tmp_path / "protection.json"
    error_file = tmp_path / "protection.error"
    call_log = tmp_path / "calls.txt"
    shell = r"""
gh() {
  if [ "$TEST_MODE" = ok ]; then
    printf '{"required_status_checks":null}'
    return 0
  fi
  printf 'gh: Branch not protected (HTTP 404)\n' >&2
  return 1
}
read_protection dev "$RESULT_FILE" "$ERROR_FILE" > "$CALL_LOG"
"""
    result = _run_shell(
        tmp_path,
        shell,
        env={
            "TEST_MODE": mode,
            "RESULT_FILE": result_file.relative_to(tmp_path).as_posix(),
            "ERROR_FILE": error_file.relative_to(tmp_path).as_posix(),
            "CALL_LOG": call_log.relative_to(tmp_path).as_posix(),
        },
    )

    assert result.returncode == 0, result.stderr
    assert call_log.read_text(encoding="utf-8").strip() == expected_existed
    assert json.loads(result_file.read_text(encoding="utf-8")) == expected_file


def test_protection_reader_rejects_an_unrelated_404(tmp_path: Path) -> None:
    result_file = tmp_path / "protection.json"
    error_file = tmp_path / "protection.error"
    shell = r"""
gh() {
  printf 'gh: Not Found (HTTP 404)\n' >&2
  return 1
}
read_protection dev "$RESULT_FILE" "$ERROR_FILE"
"""
    result = _run_shell(
        tmp_path,
        shell,
        {
            "RESULT_FILE": result_file.relative_to(tmp_path).as_posix(),
            "ERROR_FILE": error_file.relative_to(tmp_path).as_posix(),
        },
    )

    assert result.returncode != 0
    assert "HTTP 404" in result.stderr


def test_protection_reader_fails_closed_on_permission_error(tmp_path: Path) -> None:
    result_file = tmp_path / "protection.json"
    error_file = tmp_path / "protection.error"
    call_log = tmp_path / "calls.txt"
    shell = r"""
gh() {
  printf 'gh: permission denied (HTTP 403)\n' >&2
  return 1
}
read_protection dev "$RESULT_FILE" "$ERROR_FILE" > "$CALL_LOG"
"""
    result = _run_shell(
        tmp_path,
        shell,
        env={
            "RESULT_FILE": result_file.relative_to(tmp_path).as_posix(),
            "ERROR_FILE": error_file.relative_to(tmp_path).as_posix(),
            "CALL_LOG": call_log.relative_to(tmp_path).as_posix(),
        },
    )

    assert result.returncode != 0
    assert "permission denied" in result.stderr
