#!/usr/bin/env bash
# Preflight or apply required PR checks and the repository's maintained labels.
# Default mode is read-only. Pass --apply only after reviewing both branch checks.
set -euo pipefail
cd "$(dirname "$0")/.."

REPO="${GITHUB_REPOSITORY:-VforVitorio/F1-StratLab}"
PYTHON="${PYTHON:-python3}"
APPLY=false

if [ "${1:-}" = "--apply" ]; then
  APPLY=true
elif [ "$#" -gt 0 ]; then
  echo "Usage: bash scripts/setup-github.sh [--apply]" >&2
  exit 2
fi

command -v "$PYTHON" >/dev/null || { echo "Python is required for protection JSON handling." >&2; exit 2; }

required_contexts() {
  printf '%s\n' "test-$1" "lint-$1" "typecheck-$1" "pr-template-$1"
}

has_successful_contexts() {
  local pull_request="$1"
  local base="$2"
  local details final_details checks statuses final_statuses head_sha cutoff fingerprint final_fingerprint
  details=$(gh api "repos/$REPO/pulls/$pull_request" \
    --jq '{base:.base.ref,base_sha:.base.sha,head_repository:.head.repo.full_name,head_repository_id:.head.repo.id,head_ref:.head.ref,head_sha:.head.sha,updated_at:.updated_at}') || return 1
  [ "$(printf '%s' "$details" | "$PYTHON" -c 'import json,sys; print(json.load(sys.stdin)["base"])')" = "$base" ] || return 1
  [ "$(printf '%s' "$details" | "$PYTHON" -c 'import json,sys; print(json.load(sys.stdin).get("head_repository") or "")')" = "$REPO" ] || return 1
  head_sha=$(printf '%s' "$details" | "$PYTHON" -c 'import json,sys; print(json.load(sys.stdin)["head_sha"])')
  checks=$(gh pr checks "$pull_request" -R "$REPO" --json name,state,completedAt,startedAt,workflow,link 2>/dev/null) || return 1
  statuses=$(gh api "repos/$REPO/commits/$head_sha/status" 2>/dev/null) || return 1
  cutoff=$("$PYTHON" -c 'from datetime import datetime, timedelta, timezone; print((datetime.now(timezone.utc)-timedelta(days=7)).isoformat(timespec="seconds").replace("+00:00", "Z"))')
  fingerprint=$(GH_TOKEN="$(gh auth token)" GITHUB_REPOSITORY="$REPO" "$PYTHON" \
    scripts/pr_template_policy.py --check-pr-number "$pull_request") || return 1

  if ! GH_DETAILS="$details" GH_CHECKS="$checks" GH_STATUSES="$statuses" GH_CUTOFF="$cutoff" GH_REPO="$REPO" GH_BASE="$base" GH_FINGERPRINT="$fingerprint" \
    "$PYTHON" - <<'PY'
import json
import os
import re
import subprocess

details = json.loads(os.environ["GH_DETAILS"])
checks = json.loads(os.environ["GH_CHECKS"])
statuses = json.loads(os.environ["GH_STATUSES"]).get("statuses", [])
cutoff = os.environ["GH_CUTOFF"]
repo = os.environ["GH_REPO"]
base = os.environ["GH_BASE"]
fingerprint = os.environ["GH_FINGERPRINT"]

for context in (f"test-{base}", f"lint-{base}", f"typecheck-{base}"):
    candidates = [
        check
        for check in checks
        if check.get("name") == context and check.get("workflow") == "CI"
    ]
    if not candidates:
        raise SystemExit(1)
    latest = max(candidates, key=lambda check: check.get("startedAt") or check.get("completedAt") or "")
    if str(latest.get("state", "")).lower() != "success" or (latest.get("completedAt") or "") < cutoff:
        raise SystemExit(1)
    run_match = re.search(r"/actions/runs/(\d+)", latest.get("link") or "")
    if not run_match:
        raise SystemExit(1)
    run = json.loads(
        subprocess.run(
            ["gh", "api", f"repos/{repo}/actions/runs/{run_match.group(1)}"],
            check=True,
            capture_output=True,
            text=True,
        ).stdout
    )
    # GitHub can associate one run with a sibling PR that shares the same commit.
    # Match the exact base/head tuple because both PRs run the same source revision.
    associated_pr = any(
        item.get("number")
        and item.get("base", {}).get("ref") == base
        and item.get("base", {}).get("sha") == details.get("base_sha")
        and item.get("head", {}).get("sha") == details.get("head_sha")
        and (item.get("head", {}).get("repo") or {}).get("id")
        == details.get("head_repository_id")
        for item in run.get("pull_requests", [])
    )
    if (
        run.get("event") != "pull_request"
        or run.get("path") != ".github/workflows/ci.yml"
        or run.get("head_sha") != details.get("head_sha")
        or (run.get("head_repository") or {}).get("full_name") != details.get("head_repository")
        or run.get("status") != "completed"
        or run.get("conclusion") != "success"
        or not associated_pr
    ):
        raise SystemExit(1)

template_context = f"pr-template-{base}"
target = f"https://github.com/{repo}/actions/runs/"
template_statuses = [status for status in statuses if status.get("context") == template_context]
if not template_statuses:
    raise SystemExit(1)
latest_status = max(template_statuses, key=lambda status: status.get("created_at") or "")
if (
    latest_status.get("state") != "success"
    or (latest_status.get("creator") or {}).get("login") != "github-actions[bot]"
    or not (latest_status.get("target_url") or "").startswith(target)
    or (latest_status.get("created_at") or "") < cutoff
    or not (latest_status.get("description") or "").startswith(f"body:{fingerprint} ")
):
    raise SystemExit(1)
template_run_match = re.fullmatch(
    re.escape(target) + r"(\d+)", latest_status.get("target_url") or ""
)
if not template_run_match:
    raise SystemExit(1)
template_run = json.loads(
    subprocess.run(
        ["gh", "api", f"repos/{repo}/actions/runs/{template_run_match.group(1)}"],
        check=True,
        capture_output=True,
        text=True,
    ).stdout
)
template_path = template_run.get("path")
template_event = template_run.get("event")
template_source_valid = False
if template_path == ".github/workflows/pr-template.yml":
    if template_event == "pull_request_target":
        template_source_valid = (
            template_run.get("conclusion") == "success"
            and template_run.get("head_sha") == details.get("head_sha")
            and (template_run.get("head_repository") or {}).get("full_name") == details.get("head_repository")
            # GitHub attaches commit statuses to a SHA, which may be shared by sibling PRs.
            # The fingerprint above covers every open sibling body on this base and head.
            and any(
                item.get("number")
                and item.get("base", {}).get("ref") == base
                and item.get("base", {}).get("sha") == details.get("base_sha")
                and item.get("head", {}).get("sha") == details.get("head_sha")
                and (item.get("head", {}).get("repo") or {}).get("id")
                == details.get("head_repository_id")
                for item in template_run.get("pull_requests", [])
            )
        )
    elif template_event == "workflow_dispatch":
        template_source_valid = (
            template_run.get("conclusion") == "success"
            and template_run.get("head_branch") == base
            and template_run.get("head_sha") == details.get("base_sha")
            and (template_run.get("head_repository") or {}).get("full_name") == repo
        )
if template_run.get("status") != "completed" or not template_source_valid:
    raise SystemExit(1)
PY
  then
    return 1
  fi
  final_fingerprint=$(GH_TOKEN="$(gh auth token)" GITHUB_REPOSITORY="$REPO" "$PYTHON" \
    scripts/pr_template_policy.py --check-pr-number "$pull_request") || return 1
  [ "$fingerprint" = "$final_fingerprint" ] || return 1
  final_statuses=$(gh api "repos/$REPO/commits/$head_sha/status" 2>/dev/null) || return 1
  if ! GH_STATUSES_INITIAL="$statuses" GH_STATUSES_FINAL="$final_statuses" GH_BASE="$base" "$PYTHON" - <<'PY'
import json
import os

context = f"pr-template-{os.environ['GH_BASE']}"
initial = [
    status
    for status in json.loads(os.environ["GH_STATUSES_INITIAL"]).get("statuses", [])
    if status.get("context") == context
]
final = [
    status
    for status in json.loads(os.environ["GH_STATUSES_FINAL"]).get("statuses", [])
    if status.get("context") == context
]
if not initial or not final:
    raise SystemExit(1)
initial_latest = max(initial, key=lambda status: status.get("created_at") or "")
final_latest = max(final, key=lambda status: status.get("created_at") or "")
fields = ("state", "created_at", "description", "target_url")
if any(initial_latest.get(field) != final_latest.get(field) for field in fields):
    raise SystemExit(1)
PY
  then
    return 1
  fi
  final_details=$(gh api "repos/$REPO/pulls/$pull_request" \
    --jq '{base:.base.ref,base_sha:.base.sha,head_repository:.head.repo.full_name,head_repository_id:.head.repo.id,head_ref:.head.ref,head_sha:.head.sha,updated_at:.updated_at}') || return 1
  [ "$details" = "$final_details" ]
}

preflight_branch() {
  local base="$1"
  local pull_requests
  local pull_request
  pull_requests=$(gh pr list -R "$REPO" --base "$base" --state open --limit 1000 \
    --json number,headRepository --jq ".[] | select(.headRepository.nameWithOwner == \"$REPO\") | .number")
  local found=false
  while IFS= read -r pull_request; do
    [ -n "$pull_request" ] || continue
    found=true
    if ! has_successful_contexts "$pull_request" "$base"; then
      echo "PR #$pull_request to $base is missing current successful CI or template evidence." >&2
      return 1
    fi
    echo "Verified current $base checks on PR #$pull_request."
  done <<< "$pull_requests"

  if [ "$found" != true ]; then
    echo "No open same-repository PR to $base can verify the required checks." >&2
    return 1
  fi
}

read_protection() {
  local branch="$1"
  local output_file="$2"
  local error_file="$3"
  if gh api "repos/$REPO/branches/$branch/protection" >"$output_file" 2>"$error_file"; then
    echo true
  elif grep -Fq 'Branch not protected' "$error_file"; then
    printf '{}' >"$output_file"
    echo false
  else
    cat "$error_file" >&2
    return 1
  fi
}

build_protection_payload() {
  local mode="$1"
  local branch="$2"
  local existing_file="$3"
  local required_contexts_json
  required_contexts_json=$(required_contexts "$branch" | \
    "$PYTHON" -c 'import json,sys; print(json.dumps(sys.stdin.read().splitlines()))')
  REQUIRED_CONTEXTS="$required_contexts_json" "$PYTHON" - "$mode" "$branch" "$existing_file" <<'PY'
import json
import os
import sys

mode, branch, path = sys.argv[1:]
with open(path, encoding="utf-8") as source:
    old = json.load(source)

checks = old.get("required_status_checks") or {}
check_items = checks.get("checks") or []
github_actions_app_id = 15368
contexts = set(checks.get("contexts") or [])
check_sources = {}
for check in check_items:
    context = check.get("context")
    if not context:
        raise SystemExit(f"Branch {branch} has a status check without a context.")
    app_id = check.get("app_id")
    if context in check_sources and check_sources[context] != app_id:
        raise SystemExit(f"Branch {branch} has conflicting app IDs for {context}.")
    check_sources[context] = app_id
    contexts.add(context)

def actor_names(value):
    if value is None:
        return None
    result = {}
    for collection, name_key in (("users", "login"), ("teams", "slug"), ("apps", "slug")):
        names = []
        for actor in value.get(collection, []):
            name = actor if isinstance(actor, str) else actor.get(name_key) or actor.get("name")
            if name:
                names.append(name)
        result[collection] = names
    return result

def reviews_for_update(value):
    if value is None:
        return None
    result = {
        "dismiss_stale_reviews": value.get("dismiss_stale_reviews", False),
        "require_code_owner_reviews": value.get("require_code_owner_reviews", False),
        "required_approving_review_count": value.get(
            "required_approving_review_count", 0
        ),
        "require_last_push_approval": value.get("require_last_push_approval", False),
    }
    for key in ("dismissal_restrictions", "bypass_pull_request_allowances"):
        if key in value:
            result[key] = actor_names(value[key])
    return result

if mode == "apply":
    required_contexts = set(json.loads(os.environ["REQUIRED_CONTEXTS"]))
    unknown_contexts = contexts - required_contexts
    if unknown_contexts:
        names = ", ".join(sorted(unknown_contexts))
        raise SystemExit(f"Branch {branch} has unmanaged required contexts: {names}.")
    for context, source_app in check_sources.items():
        if source_app not in (None, github_actions_app_id):
            raise SystemExit(
                f"Branch {branch} pins required context {context} to a different app."
            )
    contexts.update(required_contexts)
    contexts = sorted(contexts)
    reviews = old.get("required_pull_request_reviews") or {
        "required_approving_review_count": 0,
        "dismiss_stale_reviews": False,
        "require_code_owner_reviews": False,
        "require_last_push_approval": False,
    }
    enforce_admins = True
    strict = True
    conversation_resolution = old.get("required_conversation_resolution", {}).get("enabled")
    if conversation_resolution is None:
        conversation_resolution = True
    allow_force_pushes = False
else:
    contexts = sorted(contexts)
    reviews = old.get("required_pull_request_reviews")
    enforce_admins = old.get("enforce_admins", {}).get("enabled", False)
    strict = checks.get("strict", False)
    conversation_resolution = old.get("required_conversation_resolution", {}).get("enabled", False)
    allow_force_pushes = old.get("allow_force_pushes", {}).get("enabled", False)

if mode == "restore" and not contexts:
    status_checks = None
else:
    status_checks = {"strict": strict, "contexts": contexts}
# Keep the context schema. GitHub binds recent Actions checks to their reporting app.
payload = {
    "required_status_checks": status_checks,
    "enforce_admins": enforce_admins,
    "required_pull_request_reviews": reviews_for_update(reviews),
    "required_conversation_resolution": conversation_resolution,
    "restrictions": actor_names(old.get("restrictions")),
    "required_linear_history": old.get("required_linear_history", {}).get("enabled", False),
    "allow_force_pushes": allow_force_pushes,
    "allow_deletions": old.get("allow_deletions", {}).get("enabled", False),
    "block_creations": old.get("block_creations", {}).get("enabled", False),
    "lock_branch": old.get("lock_branch", {}).get("enabled", False),
    "allow_fork_syncing": old.get("allow_fork_syncing", {}).get("enabled", False),
}
print(json.dumps(payload, separators=(",", ":")))
PY
}

restore_branch() {
  local branch="$1"
  local original_existed current_existed current_file current_error
  local current_restore original_restore
  original_existed=$(cat "$tmp/$branch.existed")
  current_file="$tmp/$branch.current.json"
  current_error="$tmp/$branch.current.error"
  current_existed=$(read_protection "$branch" "$current_file" "$current_error") || return 1

  if [ "$original_existed" = false ] && [ "$current_existed" = false ]; then
    return 0
  fi
  if [ "$original_existed" = true ] && [ "$current_existed" != true ]; then
    echo "Protection for $branch changed during rollback; leaving it untouched." >&2
    return 1
  fi

  build_protection_payload restore "$branch" "$current_file" \
    >"$tmp/$branch.current-restore.json" || return 1
  current_restore="$tmp/$branch.current-restore.json"
  if [ "$original_existed" = true ]; then
    build_protection_payload restore "$branch" "$tmp/$branch.json" \
      >"$tmp/$branch.original-restore.json" || return 1
    original_restore="$tmp/$branch.original-restore.json"
    if json_equal_files "$current_restore" "$original_restore" \
      && check_sources_equal_files "$current_file" "$tmp/$branch.json"; then
      return 0
    fi
  fi
  if ! json_equal_files "$tmp/$branch.payload" "$current_restore"; then
    echo "Protection for $branch no longer matches this update; leaving it untouched." >&2
    return 1
  fi
  if ! verify_check_sources "$branch" "$current_file"; then
    echo "Required check sources for $branch changed; leaving them untouched." >&2
    return 1
  fi

  if [ "$original_existed" = true ]; then
    build_protection_payload restore "$branch" "$tmp/$branch.json" \
      | gh api -X PUT "repos/$REPO/branches/$branch/protection" --input - >/dev/null
  else
    gh api -X DELETE "repos/$REPO/branches/$branch/protection" >/dev/null
  fi
}

json_equal_files() {
  "$PYTHON" - "$1" "$2" <<'PY'
import json
import sys

with open(sys.argv[1], encoding="utf-8") as left_file:
    left = json.load(left_file)
with open(sys.argv[2], encoding="utf-8") as right_file:
    right = json.load(right_file)
raise SystemExit(left != right)
PY
}

check_sources_equal_files() {
  "$PYTHON" - "$1" "$2" <<'PY'
import json
import sys

def sources(path):
    with open(path, encoding="utf-8") as source:
        checks = json.load(source).get("required_status_checks") or {}
    result = {context: None for context in checks.get("contexts") or []}
    for check in checks.get("checks") or []:
        context = check.get("context")
        if context:
            result[context] = check.get("app_id")
    return sorted(result.items())

raise SystemExit(sources(sys.argv[1]) != sources(sys.argv[2]))
PY
}

verify_check_sources() {
  local branch="$1"
  local protection_file="$2"
  local required_contexts_json
  required_contexts_json=$(required_contexts "$branch" | \
    "$PYTHON" -c 'import json,sys; print(json.dumps(sys.stdin.read().splitlines()))') || return 1
  REQUIRED_CONTEXTS="$required_contexts_json" "$PYTHON" - "$protection_file" <<'PY'
import json
import os
import sys

with open(sys.argv[1], encoding="utf-8") as source:
    protection = json.load(source)
checks = (protection.get("required_status_checks") or {}).get("checks") or []
required = set(json.loads(os.environ["REQUIRED_CONTEXTS"]))
for context in required:
    matches = [check for check in checks if check.get("context") == context]
    if not matches or any(check.get("app_id") != 15368 for check in matches):
        raise SystemExit(1)
PY
}

assert_protection_unchanged() {
  local branch="$1"
  local current_file="$tmp/$branch.before.json"
  local current_error="$tmp/$branch.before.error"
  local current_existed original_existed signature_state
  current_existed=$(read_protection "$branch" "$current_file" "$current_error") || return 1
  original_existed=$(cat "$tmp/$branch.existed")
  if [ "$current_existed" != "$original_existed" ]; then
    echo "Protection for $branch changed after preflight; refusing to overwrite it." >&2
    return 1
  fi
  if [ "$original_existed" = true ]; then
    signature_state=$("$PYTHON" - "$tmp/$branch.json" "$current_file" <<'PY'
import json
import sys

values = []
for path in sys.argv[1:]:
    with open(path, encoding="utf-8") as source:
        protection = json.load(source)
    signatures = protection.get("required_signatures") or {}
    values.append(bool(signatures.get("enabled", False)))
print(json.dumps(values, separators=(",", ":")))
PY
    ) || return 1
    if [ "$signature_state" != "[false,false]" ] && [ "$signature_state" != "[true,true]" ]; then
      echo "Signature protection for $branch changed after preflight; refusing to overwrite it." >&2
      return 1
    fi
    if ! check_sources_equal_files "$tmp/$branch.json" "$current_file"; then
      echo "Status check sources for $branch changed after preflight; refusing to overwrite them." >&2
      return 1
    fi
    build_protection_payload restore "$branch" "$tmp/$branch.json" \
      >"$tmp/$branch.original.json" || return 1
    build_protection_payload restore "$branch" "$current_file" \
      >"$tmp/$branch.current.json" || return 1
    if ! json_equal_files "$tmp/$branch.original.json" "$tmp/$branch.current.json"; then
      echo "Protection for $branch changed after preflight; refusing to overwrite it." >&2
      return 1
    fi
  fi
  return 0
}

verify_protection() {
  local branch="$1"
  local current_file="$tmp/$branch.verify.json"
  local current_error="$tmp/$branch.verify.error"
  local current_existed required_contexts_json
  current_existed=$(read_protection "$branch" "$current_file" "$current_error") || return 1
  [ "$current_existed" = true ] || return 1
  build_protection_payload restore "$branch" "$current_file" \
    >"$tmp/$branch.verify.payload" || return 1
  json_equal_files "$tmp/$branch.payload" "$tmp/$branch.verify.payload" || return 1
  verify_check_sources "$branch" "$current_file"
}

apply_branch_protection() {
  if ! assert_protection_unchanged dev; then
    return 1
  fi
  if ! gh api -X PUT "repos/$REPO/branches/dev/protection" --input "$tmp/dev.payload" >/dev/null; then
    echo "Could not protect dev. Restoring its previous protection." >&2
    if ! restore_branch dev; then
      echo "Could not restore dev protection; inspect GitHub settings immediately." >&2
    fi
    return 1
  fi
  if ! assert_protection_unchanged main; then
    echo "Could not protect main because its protection changed. Restoring dev." >&2
    if ! restore_branch dev; then
      echo "Could not restore dev protection; inspect GitHub settings immediately." >&2
    fi
    return 1
  fi
  if ! gh api -X PUT "repos/$REPO/branches/main/protection" --input "$tmp/main.payload" >/dev/null; then
    echo "Could not protect main. Restoring both branches to their previous protections." >&2
    if ! restore_branch main; then
      echo "Could not restore main protection; inspect GitHub settings immediately." >&2
    fi
    if ! restore_branch dev; then
      echo "Could not restore the previous dev protection; inspect GitHub settings immediately." >&2
    fi
    return 1
  fi
  if ! verify_protection dev || ! verify_protection main; then
    echo "Protection read-back did not match. Restoring both branches." >&2
    if ! restore_branch main; then
      echo "Could not restore main protection; inspect GitHub settings immediately." >&2
    fi
    if ! restore_branch dev; then
      echo "Could not restore dev protection; inspect GitHub settings immediately." >&2
    fi
    return 1
  fi
  echo "Required PR checks are active on dev and main."
}

tmp=$(mktemp -d "$PWD/.tmp-github-protection.XXXXXX")
trap 'rm -rf "$tmp"' EXIT

for branch in dev main; do
  preflight_branch "$branch"
  read_protection "$branch" "$tmp/$branch.json" "$tmp/$branch.error" >"$tmp/$branch.existed"
  build_protection_payload apply "$branch" "$tmp/$branch.json" >"$tmp/$branch.payload"
done

if [ "$APPLY" != true ]; then
  echo "Preflight passed. No GitHub settings changed. Review the required contexts, then rerun with --apply."
  exit 0
fi

if ! apply_branch_protection; then
  exit 1
fi

LABELS=(
  "bug|d73a4a|Something is not working"
  "enhancement|a2eeef|New feature or request"
  "epic|6f42c1|Tracks related work with a shared outcome"
  "security|ff0000|Security finding or hardening work"
  "audit|5319e7|Verified finding from a code, data, or product audit"
  "documentation|0075ca|Documentation work"
  "performance|fbca04|Runtime cost, load time, or resource use"
  "accessibility|0e8a16|Keyboard and assistive-technology support"
  "responsive|1d76db|Viewport and responsive-layout work"
  "priority: P0|b60205|Must fix immediately because users are blocked"
  "priority: P1|d93f0b|High-priority work for the current cycle"
  "priority: P2|fbca04|Medium-priority work for a planned cycle"
  "priority: P3|c5def5|Low-priority work without a scheduled cycle"
  "dependencies|0366d6|Dependency updates"
  "do-not-rebase|ededed|Tell auto-update-prs to skip this PR"
  "dependabot|0366d6|Dependabot-originated issue"
  "good first issue|7057ff|Suitable for a first contribution"
  "area: codebase|1f6feb|Touches src/, scripts/, or notebooks/"
  "area: deps|8957e5|Touches pyproject.toml or pip dependencies"
  "area: ci-cd|2da44e|Touches GitHub Actions workflows or Dependabot config"
  "area: docs|8b949e|Touches docs/, README, or other markdown"
  "area: tests|d4a72c|Touches tests/"
  "area: data|1f6feb|Data sources and submodule references"
  "python:uv|2b67c6|PRs that update the Python uv environment"
  "autorelease: pending|ededed|Release Please PR awaiting a release tag"
  "autorelease: tagged|ededed|Release Please PR with a published tag"
)

for entry in "${LABELS[@]}"; do
  IFS='|' read -r name color description <<< "$entry"
  gh label create "$name" --color "$color" --description "$description" --force >/dev/null
done

echo "Maintained labels synchronized. Remove retired labels only after checking all issues and pull requests."
