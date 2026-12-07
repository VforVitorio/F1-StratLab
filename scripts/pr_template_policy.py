"""Validate human PR bodies and publish the status required by branch rules."""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import sys
import unicodedata
from collections.abc import Callable
from html.parser import HTMLParser
from http.client import HTTPException
from pathlib import Path
from urllib.parse import urlencode
from urllib.request import Request, urlopen

REQUIRED_SECTIONS = {
    "dev": (
        "Summary",
        "Related work",
        "OpenSpec change",
        "Verification",
        "Risks and scope",
    ),
    "main": (
        "Promotion scope",
        "Included pull requests",
        "Issue outcomes",
        "Verification",
        "OpenSpec changes",
        "Release follow-up",
        "Known limitations",
    ),
}
STATUS_CONTEXTS = {
    "dev": "pr-template-dev",
    "main": "pr-template-main",
}
RELEASE_PLEASE_BRANCH = "release-please--branches--main--components--f1-strat-manager"
DEPENDABOT_BOT_ID = 49699333
_BLOCK_TAGS = frozenset(
    {
        "article",
        "blockquote",
        "dd",
        "details",
        "div",
        "dl",
        "dt",
        "figcaption",
        "figure",
        "h1",
        "h3",
        "h4",
        "h5",
        "h6",
        "hr",
        "li",
        "ol",
        "p",
        "section",
        "summary",
        "table",
        "tbody",
        "td",
        "tfoot",
        "th",
        "thead",
        "tr",
        "ul",
    }
)
_OTHER_HEADING_TAGS = frozenset({"h1", "h3", "h4", "h5", "h6"})
_HIDDEN_TAGS = frozenset({"head", "noscript", "rp", "script", "style", "template"})
_PLACEHOLDER_MARKERS = frozenset(
    {
        "fillin",
        "none",
        "notrun",
        "notstarted",
        "notestsrun",
        "pending",
        "placeholder",
        "tbd",
        "todo",
    }
)
_PLACEHOLDER_CONTEXT = frozenset({"evidence", "verification"})
_PLACEHOLDER_CONNECTORS = frozenset({"and", "or"})
_PLACEHOLDER_TERMS = _PLACEHOLDER_MARKERS | _PLACEHOLDER_CONTEXT | _PLACEHOLDER_CONNECTORS
_PLACEHOLDER_TERMS_BY_LENGTH = tuple(sorted(_PLACEHOLDER_TERMS, key=len, reverse=True))
_PLACEHOLDER_PHRASES = frozenset(
    {
        ("fill", "in"),
        ("no", "tests", "run"),
        ("n", "a"),
        ("not", "run"),
        ("not", "started"),
        ("t", "b", "d"),
        ("t", "o", "d", "o"),
        ("to", "do"),
    }
)


class _RenderedSectionParser(HTMLParser):
    """Collect visible level-two sections from GitHub-rendered HTML."""

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.sections: dict[str, list[str]] = {}
        self.current_heading: str | None = None
        self.heading_parts: list[str] | None = None
        self.heading_depth = 0
        self.pre_depth = 0
        self.hidden_depth = 0

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag in _HIDDEN_TAGS:
            self.hidden_depth += 1
            return
        if self.hidden_depth:
            return
        if tag == "pre":
            self._append_boundary()
            self.pre_depth += 1
            return
        if self.pre_depth:
            return
        if tag in _OTHER_HEADING_TAGS:
            if tag == "h1":
                self.current_heading = None
            else:
                self._append_boundary()
            self.heading_depth += 1
            return
        if tag == "h2":
            self.current_heading = None
            self.heading_parts = []
            return
        if self.heading_depth:
            return
        if tag in _BLOCK_TAGS or tag == "br":
            self._append_boundary()
        if tag == "img" and self.current_heading:
            image_attrs = dict(attrs)
            alt_text = image_attrs.get("alt") or ""
            dimensions = (image_attrs.get("width"), image_attrs.get("height"))
            has_unrenderable_dimension = any(
                not _has_renderable_dimension(dimension)
                for dimension in dimensions
                if dimension is not None
            )
            if alt_text.strip() and not has_unrenderable_dimension:
                self.sections[self.current_heading].append(alt_text)

    def handle_endtag(self, tag: str) -> None:
        if tag in _HIDDEN_TAGS:
            self.hidden_depth = max(0, self.hidden_depth - 1)
            return
        if self.hidden_depth:
            return
        if tag == "pre":
            self.pre_depth = max(0, self.pre_depth - 1)
            self._append_boundary()
            return
        if self.pre_depth:
            return
        if tag in _OTHER_HEADING_TAGS:
            self.heading_depth = max(0, self.heading_depth - 1)
            self._append_boundary()
            return
        if tag == "h2" and self.heading_parts is not None:
            heading_text = unicodedata.normalize("NFKC", "".join(self.heading_parts))
            heading = re.sub(r"\s+", " ", heading_text).strip().casefold()
            self.current_heading = heading or None
            if self.current_heading:
                self.sections.setdefault(self.current_heading, [])
            self.heading_parts = None
            return
        if tag in _BLOCK_TAGS or tag == "br":
            self._append_boundary()

    def handle_data(self, data: str) -> None:
        if self.pre_depth or self.hidden_depth or self.heading_depth:
            return
        if self.heading_parts is not None:
            self.heading_parts.append(data)
        elif self.current_heading:
            self.sections[self.current_heading].append(data)

    def _append_boundary(self) -> None:
        if not self.current_heading or self.heading_parts is not None:
            return
        parts = self.sections[self.current_heading]
        if not parts or not parts[-1].endswith((" ", "\n", "\t")):
            parts.append(" ")


def _has_reviewable_visible_text(parts: list[str]) -> bool:
    text = _normalized_visible_text(parts, "")
    if not text or not any(character.isalnum() for character in text):
        return False
    return not (
        _is_placeholder_only(text) or _is_placeholder_only(_normalized_visible_text(parts, " "))
    )


def _normalized_visible_text(parts: list[str], separator: str) -> str:
    normalized_text = unicodedata.normalize("NFKD", separator.join(parts))
    visible_text = "".join(
        character
        for character in normalized_text
        if character.isspace() or _is_reviewable_character(character)
    )
    return re.sub(r"\s+", " ", visible_text).strip()


def _is_placeholder_only(text: str) -> bool:
    words = re.findall(r"[^\W_]+", text.casefold())
    position = 0
    found_placeholder = False
    while position < len(words):
        word = words[position]
        if word in _PLACEHOLDER_CONTEXT or word in _PLACEHOLDER_CONNECTORS:
            position += 1
            continue
        phrase_length = _placeholder_phrase_length(words, position)
        if phrase_length:
            found_placeholder = True
            position += phrase_length
            continue
        is_placeholder_word, contains_marker = _placeholder_word_flags(words[position])
        if not is_placeholder_word:
            return False
        found_placeholder |= contains_marker
        position += 1
    return found_placeholder


def _placeholder_phrase_length(words: list[str], start: int) -> int:
    for phrase in _PLACEHOLDER_PHRASES:
        if tuple(words[start : start + len(phrase)]) == phrase:
            return len(phrase)
    return int(words[start] in _PLACEHOLDER_MARKERS)


def _placeholder_word_flags(word: str) -> tuple[bool, bool]:
    position = 0
    contains_marker = False
    while position < len(word):
        term = next(
            (
                candidate
                for candidate in _PLACEHOLDER_TERMS_BY_LENGTH
                if word.startswith(candidate, position)
            ),
            None,
        )
        if term is None:
            return False, False
        contains_marker |= term in _PLACEHOLDER_MARKERS
        position += len(term)
    return True, contains_marker


def _is_reviewable_character(character: str) -> bool:
    category = unicodedata.category(character)
    if category.startswith(("C", "M")):
        return False
    name = unicodedata.name(character, "")
    return not any(
        marker in name
        for marker in (
            "FILLER",
            "VARIATION SELECTOR",
            "COMBINING GRAPHEME JOINER",
            "BRAILLE PATTERN BLANK",
        )
    )


def _has_renderable_dimension(value: str) -> bool:
    position = 0
    while position < len(value) and value[position] in "\t\n\f\r ":
        position += 1

    start = position
    while position < len(value) and "0" <= value[position] <= "9":
        position += 1

    # HTML parses the leading integer and ignores trailing characters.
    return any("0" < digit <= "9" for digit in value[start:position])


def validate_rendered_body(base: str, rendered_html: str) -> list[str]:
    """Validate required sections in HTML rendered by GitHub's GFM endpoint."""
    if base not in REQUIRED_SECTIONS:
        return [f"Unsupported PR target '{base}'. Expected 'dev' or 'main'."]

    parser = _RenderedSectionParser()
    parser.feed(rendered_html)
    parser.close()
    missing = [
        heading
        for heading in REQUIRED_SECTIONS[base]
        if not _has_reviewable_visible_text(parser.sections.get(heading.casefold(), []))
    ]
    if missing:
        return ["Complete these sections with reviewable content: " + ", ".join(missing)]
    return []


def trusted_bot_reason(pull: dict, repository: str) -> str | None:
    """Allow only the documented same-repository automation PRs to skip prose."""
    author = pull.get("user", {}).get("login", "")
    author_id = pull.get("user", {}).get("id")
    base = pull.get("base", {}).get("ref", "")
    head = pull.get("head", {})
    head_ref = head.get("ref", "")
    head_repo = (head.get("repo") or {}).get("full_name", "")

    if (
        author == "dependabot[bot]"
        and author_id == DEPENDABOT_BOT_ID
        and base in REQUIRED_SECTIONS
        and head_repo.casefold() == repository.casefold()
        and head_ref.startswith("dependabot/")
    ):
        return "Verified Dependabot PR. Human prose template is not applicable."

    if (
        author == "github-actions[bot]"
        and author_id == 41898282
        and base == "main"
        and head_repo.casefold() == repository.casefold()
        and head_ref == RELEASE_PLEASE_BRANCH
    ):
        return "Verified Release Please PR. Human prose template is not applicable."
    return None


def _github_request(
    url: str,
    token: str,
    method: str = "GET",
    payload: dict | None = None,
    response_format: str = "json",
) -> dict | list | str:
    data = json.dumps(payload).encode("utf-8") if payload is not None else None
    request = Request(
        url,
        data=data,
        method=method,
        headers={
            "Accept": "text/html" if response_format == "html" else "application/vnd.github+json",
            "Authorization": f"Bearer {token}",
            "X-GitHub-Api-Version": "2022-11-28",
            "Content-Type": "application/json",
        },
    )
    try:
        with urlopen(request, timeout=15) as response:
            result = response.read().decode("utf-8")
            if response_format == "html":
                if response.headers.get_content_type() != "text/html":
                    raise RuntimeError("GitHub Markdown API returned an unexpected content type.")
                return result
            return json.loads(result)
    except (HTTPException, OSError):
        raise RuntimeError("GitHub API request failed.") from None


def _render_gfm(body: str, repository: str, token: str) -> str:
    """Use GitHub's renderer so policy checks follow the Markdown readers see."""
    rendered = _github_request(
        "https://api.github.com/markdown",
        token,
        method="POST",
        payload={"text": body, "mode": "gfm", "context": repository},
        response_format="html",
    )
    if not isinstance(rendered, str):
        raise RuntimeError("GitHub Markdown API returned a non-HTML response.")
    return rendered


def _get_pull_request(repository: str, number: int, token: str) -> dict:
    url = f"https://api.github.com/repos/{repository}/pulls/{number}"
    return _github_request(url, token)


def _list_open_pull_requests(repository: str, base: str, token: str) -> list[dict]:
    """List current open PRs for one base so shared-SHA statuses cover all bodies."""
    pull_requests = []
    for page in range(1, 11):
        query = urlencode({"state": "open", "base": base, "per_page": 100, "page": page})
        url = f"https://api.github.com/repos/{repository}/pulls?{query}"
        results = _github_request(url, token)
        if not isinstance(results, list):
            raise RuntimeError("The GitHub API returned an invalid pull-request list.")
        pull_requests.extend(results)
        if len(results) < 100:
            return pull_requests
    raise RuntimeError(
        "More than 1,000 open pull requests share this base; refusing to publish a partial result."
    )


def _pull_requests_for_head(pull_requests: list[dict], base: str, head_sha: str) -> list[dict]:
    return [
        pull
        for pull in pull_requests
        if pull.get("state") == "open"
        and pull.get("base", {}).get("ref") == base
        and pull.get("head", {}).get("sha") == head_sha
    ]


def _active_template_target(pull: dict, pull_requests: list[dict]) -> dict | None:
    """Refresh a shared commit status through an open PR when its trigger closes."""
    if pull.get("state") == "open":
        return pull
    siblings = _pull_requests_for_head(
        pull_requests,
        pull.get("base", {}).get("ref", ""),
        pull.get("head", {}).get("sha", ""),
    )
    return min(siblings, key=lambda sibling: sibling.get("number", 0), default=None)


def _pull_request_snapshot(pull_requests: list[dict], base: str, head_sha: str) -> list[tuple]:
    """Capture bodies and identities for PRs sharing a status context's SHA."""
    return sorted(
        (
            pull.get("number"),
            pull.get("body") or "",
            pull.get("user", {}).get("login", ""),
            pull.get("head", {}).get("repo", {}).get("full_name", ""),
        )
        for pull in _pull_requests_for_head(pull_requests, base, head_sha)
    )


def _body_fingerprint(snapshot: list[tuple]) -> str:
    """Identify the exact set of open same-head PR bodies checked by this run."""
    serialized = json.dumps(snapshot, ensure_ascii=False, separators=(",", ":"))
    return hashlib.sha256(serialized.encode("utf-8")).hexdigest()[:12]


def validate_same_head_pr_bodies(
    pull_requests: list[dict],
    repository: str,
    current_number: int,
    base: str,
    head_sha: str,
    render_markdown: Callable[[str], str],
) -> list[str]:
    """Require every open PR sharing the required status to have a valid body."""
    candidates = _pull_requests_for_head(pull_requests, base, head_sha)
    if not any(pull.get("number") == current_number for pull in candidates):
        return [f"PR #{current_number} is no longer open at the validated head."]

    errors = []
    for pull in candidates:
        if trusted_bot_reason(pull, repository):
            continue
        errors.extend(
            f"PR #{pull.get('number')}: {error}"
            for error in validate_rendered_body(base, render_markdown(pull.get("body") or ""))
        )
    return errors


def _publish_status(
    repository: str,
    pull: dict,
    token: str,
    context: str,
    state: str,
    description: str,
    target_url: str,
) -> None:
    sha = pull.get("head", {}).get("sha")
    if not sha:
        raise RuntimeError("The pull request API returned no head SHA.")
    payload = {
        "state": state,
        "context": context,
        "description": description[:140],
    }
    if target_url:
        payload["target_url"] = target_url
    url = f"https://api.github.com/repos/{repository}/statuses/{sha}"
    _github_request(url, token, method="POST", payload=payload)


def _read_pull_request_from_event(event_path: str) -> int:
    event = json.loads(Path(event_path).read_text(encoding="utf-8"))
    pull = event.get("pull_request") or {}
    number = pull.get("number")
    if not isinstance(number, int):
        raise RuntimeError("The workflow event does not contain a pull request number.")
    return number


def _run_check_only(args: argparse.Namespace) -> int:
    if not args.base or not args.body_file:
        print("--check-only requires --base and --body-file", file=sys.stderr)
        return 2
    if not getattr(args, "render_with_github", False):
        print(
            "--check-only requires --render-with-github to send the body file to GitHub.",
            file=sys.stderr,
        )
        return 2
    repository = os.environ.get("GITHUB_REPOSITORY", "")
    token = os.environ.get("GH_TOKEN", "")
    if not repository or not token:
        print(
            "--check-only requires GITHUB_REPOSITORY and GH_TOKEN for GitHub Markdown rendering",
            file=sys.stderr,
        )
        return 2
    try:
        body = Path(args.body_file).read_text(encoding="utf-8")
        rendered_html = _render_gfm(body, repository, token)
    except (OSError, ValueError, RuntimeError):
        print("GitHub Markdown rendering failed.", file=sys.stderr)
        return 2
    errors = validate_rendered_body(args.base, rendered_html)
    if errors:
        for error in errors:
            print(error, file=sys.stderr)
        return 1
    print(f"Template sections are complete for base '{args.base}'.")
    return 0


def _run_read_only_api_check(args: argparse.Namespace) -> int:
    repository = os.environ.get("GITHUB_REPOSITORY", "")
    token = os.environ.get("GH_TOKEN", "")
    if not repository or not token:
        print("GITHUB_REPOSITORY and GH_TOKEN are required.", file=sys.stderr)
        return 2

    try:
        pull = _get_pull_request(repository, args.check_pr_number, token)
        base = pull.get("base", {}).get("ref", "")
        head_sha = pull.get("head", {}).get("sha", "")
        if pull.get("state") != "open" or base not in STATUS_CONTEXTS or not head_sha:
            print("The pull request is closed or targets an unsupported branch.", file=sys.stderr)
            return 1

        first_page = _list_open_pull_requests(repository, base, token)
        first_snapshot = _pull_request_snapshot(first_page, base, head_sha)
        final_page = _list_open_pull_requests(repository, base, token)
        final_snapshot = _pull_request_snapshot(final_page, base, head_sha)
        if first_snapshot != final_snapshot:
            print("A PR sharing this head changed during preflight.", file=sys.stderr)
            return 1

        errors = validate_same_head_pr_bodies(
            final_page,
            repository,
            args.check_pr_number,
            base,
            head_sha,
            lambda body: _render_gfm(body, repository, token),
        )
        if errors:
            for error in errors:
                print(error, file=sys.stderr)
            return 1
        print(_body_fingerprint(final_snapshot))
        return 0
    except (OSError, ValueError, RuntimeError):
        print("Read-only pull request validation failed.", file=sys.stderr)
        return 2


def _run_api_check(args: argparse.Namespace) -> int:
    repository = os.environ.get("GITHUB_REPOSITORY", "")
    token = os.environ.get("GH_TOKEN", "")
    if not repository or not token:
        print("GITHUB_REPOSITORY and GH_TOKEN are required.", file=sys.stderr)
        return 2

    try:
        number = args.pr_number or _read_pull_request_from_event(
            args.event_file or os.environ.get("GITHUB_EVENT_PATH", "")
        )
        pull = _get_pull_request(repository, number, token)
        expected_base_ref = getattr(args, "expected_base_ref", None)
        if expected_base_ref and pull.get("base", {}).get("ref") != expected_base_ref:
            print(
                "The PR base changed before the dispatched validation started.",
                file=sys.stderr,
            )
            return 1
        expected_head_sha = getattr(args, "expected_head_sha", None)
        if expected_head_sha and pull.get("head", {}).get("sha") != expected_head_sha:
            print(
                "The PR head changed before the dispatched validation started.",
                file=sys.stderr,
            )
            return 1
        if pull.get("state") == "closed":
            base = pull.get("base", {}).get("ref", "")
            closed_page = _list_open_pull_requests(repository, base, token)
            pull = _active_template_target(pull, closed_page)
            if pull is None:
                print("No open PR shares this head; no template status needs refreshing.")
                return 0
            number = pull["number"]
        elif pull.get("state") != "open":
            print("The pull request is neither open nor closed.", file=sys.stderr)
            return 1
        base = pull.get("base", {}).get("ref", "")
        context = STATUS_CONTEXTS.get(base)
        if not context:
            print(f"Unsupported PR target '{base}'. Expected 'dev' or 'main'.", file=sys.stderr)
            return 2

        _publish_status(
            repository,
            pull,
            token,
            context,
            "pending",
            "PR template validation is running.",
            "",
        )

        latest = _get_pull_request(repository, number, token)
        latest_base = latest.get("base", {}).get("ref", "")
        if (
            latest.get("state") != "open"
            or latest.get("head", {}).get("sha") != pull.get("head", {}).get("sha")
            or latest_base != base
        ):
            print(
                "The PR head or base changed during validation; a new run must validate it.",
                file=sys.stderr,
            )
            return 1
        pull = latest

        first_page = _list_open_pull_requests(repository, base, token)
        first_snapshot = _pull_request_snapshot(
            first_page, base, pull.get("head", {}).get("sha", "")
        )

        final_pull = _get_pull_request(repository, number, token)
        if (
            final_pull.get("state") != "open"
            or final_pull.get("head", {}).get("sha") != pull.get("head", {}).get("sha")
            or final_pull.get("base", {}).get("ref") != base
        ):
            print(
                "The PR head or base changed during validation; a new run must validate it.",
                file=sys.stderr,
            )
            return 1

        final_page = _list_open_pull_requests(repository, base, token)
        final_snapshot = _pull_request_snapshot(
            final_page, base, final_pull.get("head", {}).get("sha", "")
        )
        if final_snapshot != first_snapshot:
            print(
                "A PR sharing this head changed during validation; a new run must validate it.",
                file=sys.stderr,
            )
            return 1
        errors = validate_same_head_pr_bodies(
            final_page,
            repository,
            number,
            base,
            final_pull.get("head", {}).get("sha", ""),
            lambda body: _render_gfm(body, repository, token),
        )
        pull = final_pull
        reason = trusted_bot_reason(pull, repository)
        state = "failure" if errors else "success"
        description = (
            "; ".join(errors)
            if errors
            else (reason or "Required sections are complete for all PRs sharing this head.")
        )
        description = f"body:{_body_fingerprint(final_snapshot)} {description}"

        run_id = os.environ.get("GITHUB_RUN_ID")
        server = os.environ.get("GITHUB_SERVER_URL", "https://github.com").rstrip("/")
        target_url = f"{server}/{repository}/actions/runs/{run_id}" if run_id else ""
        _publish_status(repository, pull, token, context, state, description, target_url)
        print(f"{context}: {state}.")
        return 0 if state == "success" else 1
    except (OSError, ValueError, RuntimeError):
        print("Pull request template validation failed.", file=sys.stderr)
        return 2


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--event-file", help="GitHub pull_request_target event JSON")
    parser.add_argument("--pr-number", type=int, help="Fetch and validate a PR by number")
    parser.add_argument(
        "--expected-base-ref", help="Reject a dispatched validation for a stale PR base"
    )
    parser.add_argument(
        "--expected-head-sha", help="Reject a dispatched validation for a stale PR head"
    )
    parser.add_argument(
        "--check-pr-number", type=int, help="Read-only check of a current PR and same-head siblings"
    )
    parser.add_argument(
        "--check-only", action="store_true", help="Render and validate a local template body"
    )
    parser.add_argument(
        "--render-with-github",
        action="store_true",
        help="Explicitly send the body file to GitHub's GFM renderer",
    )
    parser.add_argument(
        "--base", choices=tuple(REQUIRED_SECTIONS), help="Base branch for --check-only"
    )
    parser.add_argument("--body-file", help="Markdown file to validate with --check-only")
    args = parser.parse_args()
    if args.check_only:
        return _run_check_only(args)
    if args.check_pr_number is not None:
        return _run_read_only_api_check(args)
    return _run_api_check(args)


if __name__ == "__main__":
    raise SystemExit(main())
