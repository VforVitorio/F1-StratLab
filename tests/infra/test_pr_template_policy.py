"""Validate the GFM HTML used by the required pull-request status."""

import subprocess
import sys
import textwrap
from argparse import Namespace
from collections.abc import Callable
from http.client import BadStatusLine
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest

import scripts.pr_template_policy as policy
from scripts.pr_template_policy import (
    REQUIRED_SECTIONS,
    STATUS_CONTEXTS,
    _active_template_target,
    _body_fingerprint,
    trusted_bot_reason,
    validate_rendered_body,
    validate_same_head_pr_bodies,
)


def _rendered_body(base: str, section_html: str = "<p>Recorded evidence.</p>") -> str:
    return "\n".join(
        f'<h2 dir="auto">{heading}</h2>{section_html}' for heading in REQUIRED_SECTIONS[base]
    )


def test_rendered_sections_are_base_specific() -> None:
    development = _rendered_body("dev")
    promotion = _rendered_body("main")

    assert validate_rendered_body("dev", development) == []
    assert validate_rendered_body("main", promotion) == []
    assert validate_rendered_body("main", development)


def test_missing_heading_is_reported() -> None:
    body = _rendered_body("dev").replace('<h2 dir="auto">Summary</h2>', "")

    errors = validate_rendered_body("dev", body)

    assert len(errors) == 1
    assert "Summary" in errors[0]


def test_empty_links_reference_definitions_and_anchors_have_no_visible_content() -> None:
    for section_html in (
        '<p><a href="https://example.test"></a></p>',
        '<p><a href="https://example.test"> </a></p>',
        '<p><a href="https://example.test"></a><span></span></p>',
    ):
        errors = validate_rendered_body("dev", _rendered_body("dev", section_html))
        assert len(errors) == 1
        assert "Summary" in errors[0]


def test_empty_reference_definitions_are_not_visible_content() -> None:
    body = _rendered_body("dev", "<p></p>")

    errors = validate_rendered_body("dev", body)

    assert len(errors) == 1
    assert "Summary" in errors[0]


def test_visible_markdown_links_references_and_autolinks_count_as_content() -> None:
    for section_html in (
        '<p><a href="https://example.test">Evidence</a></p>',
        '<p><a href="https://example.test">https://example.test</a></p>',
        '<p><a href="https://github.com/VforVitorio/F1-StratLab/pull/1413">#1413</a></p>',
        '<p>Pending <a href="https://github.com/VforVitorio/F1-StratLab/pull/1413">#1413</a></p>',
        "<p>Evidence from the rendered section.</p>",
        "<p>50 tests were run.</p>",
        "<p>Verification: 50 tests run.</p>",
        "<p>Verification: 0 pending</p>",
        '<p><img width="12" height="8" alt="Screenshot evidence"></p>',
    ):
        assert validate_rendered_body("dev", _rendered_body("dev", section_html)) == []


def test_rendered_placeholders_and_unchecked_lists_do_not_count() -> None:
    for section_html in (
        "<p>TODO</p>",
        "<p>TODO.</p>",
        "<p>Verification pending</p>",
        "<p>Evidence: TODO</p>",
        "<p>Verification: TBD</p>",
        "<p>Evidence: fill in</p>",
        "<p>Evidence: not run</p>",
        "<p>Verification: not started</p>",
        "<p>TODO / TODO</p>",
        "<p>Evidence/TODO</p>",
        "<p>TODO_</p>",
        "<p>N/A</p>",
        "<p>not run / not run</p>",
        "<ul><li>Evidence: TODO</li><li>Verification: TBD</li></ul>",
        "<ul><li>fill in</li><li>fill in</li></ul>",
        "<p>T.B.D.</p>",
        "<p>T.O.D.O.</p>",
        "<p><kbd>TODO</kbd><kbd>TBD</kbd></p>",
        "<p><span>TODO</span><span>TODO</span></p>",
        "<p><kbd>T</kbd><kbd>ODO</kbd><kbd>TBD</kbd></p>",
        "<p><kbd>T</kbd><kbd>ODO</kbd><kbd>not run</kbd></p>",
        "<p><span>T</span><span>ODO</span><span>TODO</span></p>",
        "<ul><li>TODO</li></ul>",
        "<ul><li>TODO</li><li>TODO</li></ul>",
        "<ul><li>TODO.</li><li>TODO.</li></ul>",
        "<ol><li>TODO</li></ol>",
        '<ol><li><input type="checkbox" disabled=""></li></ol>',
    ):
        errors = validate_rendered_body("dev", _rendered_body("dev", section_html))
        assert len(errors) == 1
        assert "Summary" in errors[0]


def test_inline_markup_preserves_heading_and_placeholder_text() -> None:
    body = _rendered_body("dev").replace("Summary</h2>", "Sum<strong>ma</strong>ry</h2>")
    assert validate_rendered_body("dev", body) == []

    errors = validate_rendered_body("dev", _rendered_body("dev", "<p>TO<strong>DO</strong></p>"))
    assert len(errors) == 1
    assert "Summary" in errors[0]


def test_invisible_fillers_and_zero_sized_images_do_not_count() -> None:
    for section_html in (
        "<p>\u3164</p>",
        "<p>&#x3164;</p>",
        "<p>TO\u3164DO</p>",
        "<p>TO\u17b4DO</p>",
        "<p>TO\u17b5DO</p>",
        "<p>TO\u0301DO</p>",
        "<p>TÓDO</p>",
        '<p><img width="0" height="0" alt="Recorded evidence"></p>',
        '<p><img width="0%" height="0%" alt="Recorded evidence"></p>',
        '<p><img width="0PX" height="0PX" alt="Recorded evidence"></p>',
        '<p><img width="0.001" height="0.001" alt="Recorded evidence"></p>',
        '<p><img width="0_1" height="0_1" alt="Recorded evidence"></p>',
        '<p><img width="0.1e2" height="0.1e2" alt="Recorded evidence"></p>',
    ):
        errors = validate_rendered_body("dev", _rendered_body("dev", section_html))
        assert len(errors) == 1
        assert "Summary" in errors[0]


def test_block_boundaries_preserve_split_placeholders_and_ignore_ruby_fallback() -> None:
    for section_html in (
        "<p>Verification</p><p>pending</p>",
        "<p>Verification<br>pending</p>",
        "<ruby><rp>Recorded evidence.</rp></ruby>",
    ):
        errors = validate_rendered_body("dev", _rendered_body("dev", section_html))
        assert len(errors) == 1
        assert "Summary" in errors[0]


def test_image_inside_next_heading_cannot_complete_previous_section() -> None:
    body = "".join(
        (
            "<h2>Summary</h2>",
            '<h2>Related work <img width="20" height="20" alt="Recorded evidence"></h2>',
            "<p>Related work details.</p>",
            "".join(
                f"<h2>{heading}</h2><p>Evidence.</p>" for heading in REQUIRED_SECTIONS["dev"][2:]
            ),
        )
    )

    errors = validate_rendered_body("dev", body)

    assert len(errors) == 1
    assert "Summary" in errors[0]


def test_nonsection_headings_do_not_leak_content_into_previous_section() -> None:
    tail = "".join(
        f"<h2>{heading}</h2><p>Evidence.</p>" for heading in REQUIRED_SECTIONS["dev"][1:]
    )
    for heading_content in (
        "<h1>Appendix</h1><p>Unrelated evidence.</p>",
        '<h3><img width="20" height="20" alt="Recorded evidence"></h3>',
    ):
        errors = validate_rendered_body("dev", "<h2>Summary</h2>" + heading_content + tail)
        assert len(errors) == 1
        assert "Summary" in errors[0]

    valid = _rendered_body("dev").replace(
        "Summary</h2><p>Recorded evidence.</p>",
        "Summary</h2><h3>Checks</h3><p>Recorded evidence.</p>",
    )
    assert validate_rendered_body("dev", valid) == []


def test_repeated_placeholder_text_does_not_trigger_backtracking() -> None:
    code = textwrap.dedent(
        """\
        from scripts.pr_template_policy import (
            REQUIRED_SECTIONS,
            _has_renderable_dimension,
            validate_rendered_body,
        )
        body = []
        for heading in REQUIRED_SECTIONS["dev"]:
            content = "TODO " * 20 + "Recorded evidence." if heading == "Summary" else "Recorded evidence."
            body.append(f"<h2>{heading}</h2><p>{content}</p>")
        assert not validate_rendered_body("dev", "".join(body))
        assert _has_renderable_dimension("1" + (" " * 60000) + "!")
        marks = chr(0x0315) * 30000 + chr(0x0300) * 30000
        body = []
        for heading in REQUIRED_SECTIONS["dev"]:
            content = "TO" + marks + "DO" if heading == "Summary" else "Recorded evidence."
            body.append(f"<h2>{heading}</h2><p>{content}</p>")
        errors = validate_rendered_body("dev", "".join(body))
        assert errors and "Summary" in errors[0]
        """
    )
    result = subprocess.run(
        [sys.executable, "-c", code], capture_output=True, text=True, timeout=2, check=False
    )

    assert result.returncode == 0, result.stderr


def test_github_renderer_rejects_non_html_content_type(monkeypatch) -> None:
    response = MagicMock()
    response.__enter__.return_value = response
    response.headers = SimpleNamespace(get_content_type=lambda: "application/json")
    response.read.return_value = b'{"message":"<h2>Summary</h2>evidence"}'
    monkeypatch.setattr(policy, "urlopen", lambda *args, **kwargs: response)

    with pytest.raises(RuntimeError, match="unexpected content type"):
        policy._github_request("https://api.github.test/markdown", "token", response_format="html")


def test_bad_http_status_line_is_wrapped_without_response_text(monkeypatch) -> None:
    def malformed_response(*args, **kwargs):
        raise BadStatusLine("synthetic-secret-response")

    monkeypatch.setattr(policy, "urlopen", malformed_response)

    with pytest.raises(RuntimeError, match="GitHub API request failed") as error:
        policy._github_request("https://api.github.test/markdown", "token")

    assert "synthetic-secret-response" not in str(error.value)
    assert error.value.__suppress_context__


def test_headings_inside_code_and_pre_blocks_do_not_create_sections() -> None:
    body = (
        "<pre><code>"
        + "\n".join(f"## {heading}\nEvidence." for heading in REQUIRED_SECTIONS["dev"])
        + "</code></pre>"
    )

    assert validate_rendered_body("dev", body)


def test_preformatted_examples_do_not_count_as_section_evidence() -> None:
    body = "".join(
        f"<h2>{heading}</h2><pre><code>Evidence.</code></pre>"
        for heading in REQUIRED_SECTIONS["dev"]
    )

    assert validate_rendered_body("dev", body)


def test_renderer_requests_github_gfm_with_repository_context(monkeypatch) -> None:
    captured = {}
    expected_html = _rendered_body("dev")

    def fake_request(url, token, method="GET", payload=None, response_format="json"):
        captured.update(
            url=url,
            token=token,
            method=method,
            payload=payload,
            response_format=response_format,
        )
        return expected_html

    monkeypatch.setattr(policy, "_github_request", fake_request)

    rendered = policy._render_gfm("## Summary\nEvidence", "VforVitorio/F1-StratLab", "test-token")

    assert rendered == expected_html
    assert captured == {
        "url": "https://api.github.com/markdown",
        "token": "test-token",
        "method": "POST",
        "payload": {
            "text": "## Summary\nEvidence",
            "mode": "gfm",
            "context": "VforVitorio/F1-StratLab",
        },
        "response_format": "html",
    }


def test_check_only_requires_explicit_opt_in_before_uploading_a_local_body(
    monkeypatch, capsys
) -> None:
    def reject_unexpected_render(*args, **kwargs):
        raise AssertionError("local content was sent without explicit opt-in")

    monkeypatch.setattr(policy, "_render_gfm", reject_unexpected_render)

    result = policy._run_check_only(
        Namespace(base="dev", body_file="private-draft.md", render_with_github=False)
    )

    assert result == 2
    assert "--render-with-github" in capsys.readouterr().err


def test_same_head_status_validates_every_sibling_with_github_rendering() -> None:
    current = {
        "number": 10,
        "state": "open",
        "base": {"ref": "dev"},
        "head": {
            "sha": "same-sha",
            "ref": "feature/a",
            "repo": {"full_name": "VforVitorio/F1-StratLab"},
        },
        "user": {"login": "VforVitorio"},
        "body": "valid body",
    }
    sibling = {
        **current,
        "number": 11,
        "head": {**current["head"], "ref": "feature/b"},
        "body": "incomplete body",
    }
    rendered = {
        "valid body": _rendered_body("dev"),
        "incomplete body": "<h2>Summary</h2><p>Incomplete.</p>",
    }
    renderer: Callable[[str], str] = rendered.__getitem__

    errors = validate_same_head_pr_bodies(
        [current, sibling],
        "VforVitorio/F1-StratLab",
        10,
        "dev",
        "same-sha",
        renderer,
    )

    assert errors
    assert "PR #11" in errors[0]


def test_body_fingerprint_changes_when_any_shared_pr_body_changes() -> None:
    original = [(10, "body", "VforVitorio", "VforVitorio/F1-StratLab")]
    changed = [(10, "changed", "VforVitorio", "VforVitorio/F1-StratLab")]

    assert _body_fingerprint(original) != _body_fingerprint(changed)


def test_closed_shared_head_pr_refreshes_status_for_an_open_sibling() -> None:
    closed = {
        "number": 10,
        "state": "closed",
        "base": {"ref": "dev"},
        "head": {"sha": "same-sha"},
    }
    sibling = {
        "number": 11,
        "state": "open",
        "base": {"ref": "dev"},
        "head": {"sha": "same-sha"},
    }

    assert _active_template_target(closed, []) is None
    assert _active_template_target(closed, [sibling]) == sibling
    assert _active_template_target(sibling, [sibling]) == sibling


def test_dependabot_exception_requires_login_id_and_same_repository() -> None:
    pull = {
        "user": {"login": "dependabot[bot]", "id": 49699333},
        "base": {"ref": "dev"},
        "head": {
            "ref": "dependabot/pip/pillow-13.0.0",
            "repo": {"full_name": "VforVitorio/F1-StratLab"},
        },
    }
    assert trusted_bot_reason(pull, "VforVitorio/F1-StratLab")
    pull["user"]["id"] = 1
    assert trusted_bot_reason(pull, "VforVitorio/F1-StratLab") is None
    pull["user"] = {"login": "dependabot[bot]", "id": 49699333}
    pull["head"]["repo"]["full_name"] = "attacker/fork"
    assert trusted_bot_reason(pull, "VforVitorio/F1-StratLab") is None


def test_release_please_exception_requires_exact_bot_branch_and_base() -> None:
    pull = {
        "user": {"login": "github-actions[bot]", "id": 41898282},
        "base": {"ref": "main"},
        "head": {
            "ref": "release-please--branches--main--components--f1-strat-manager",
            "repo": {"full_name": "VforVitorio/F1-StratLab"},
        },
    }
    assert trusted_bot_reason(pull, "VforVitorio/F1-StratLab")
    pull["head"]["ref"] = "other-automation"
    assert trusted_bot_reason(pull, "VforVitorio/F1-StratLab") is None


def test_template_status_context_is_distinct_by_base() -> None:
    assert STATUS_CONTEXTS == {
        "dev": "pr-template-dev",
        "main": "pr-template-main",
    }


def test_dispatched_validation_rejects_a_stale_head_before_publishing(monkeypatch) -> None:
    requests = []
    pull = {
        "number": 10,
        "state": "open",
        "base": {"ref": "dev"},
        "head": {"sha": "current-head"},
    }

    def fake_request(url, token, method="GET", payload=None):
        requests.append((url, method, payload))
        return pull

    monkeypatch.setenv("GITHUB_REPOSITORY", "VforVitorio/F1-StratLab")
    monkeypatch.setenv("GH_TOKEN", "test-token")
    monkeypatch.setattr(policy, "_github_request", fake_request)
    monkeypatch.setattr(
        policy,
        "_publish_status",
        lambda *args, **kwargs: (_ for _ in ()).throw(AssertionError("stale run published")),
    )

    result = policy._run_api_check(
        Namespace(
            pr_number=10,
            event_file=None,
            expected_base_ref="dev",
            expected_head_sha="stale-head",
        )
    )

    assert result == 1
    assert len(requests) == 1


def test_dispatched_validation_rejects_a_stale_base_before_publishing(monkeypatch) -> None:
    requests = []
    pull = {
        "number": 10,
        "state": "open",
        "base": {"ref": "main"},
        "head": {"sha": "current-head"},
    }

    def fake_request(url, token, method="GET", payload=None):
        requests.append((url, method, payload))
        return pull

    monkeypatch.setenv("GITHUB_REPOSITORY", "VforVitorio/F1-StratLab")
    monkeypatch.setenv("GH_TOKEN", "test-token")
    monkeypatch.setattr(policy, "_github_request", fake_request)
    monkeypatch.setattr(
        policy,
        "_publish_status",
        lambda *args, **kwargs: (_ for _ in ()).throw(AssertionError("stale run published")),
    )

    result = policy._run_api_check(
        Namespace(
            pr_number=10,
            event_file=None,
            expected_base_ref="dev",
            expected_head_sha="current-head",
        )
    )

    assert result == 1
    assert len(requests) == 1


def test_success_log_does_not_include_the_body_fingerprint(monkeypatch, capsys) -> None:
    pull = {
        "number": 10,
        "state": "open",
        "body": "private body marker",
        "user": {"login": "human", "id": 1},
        "base": {"ref": "dev", "sha": "base-head"},
        "head": {
            "sha": "pr-head",
            "ref": "feature",
            "repo": {"full_name": "VforVitorio/F1-StratLab", "id": 5},
        },
    }
    published = []

    def fake_request(url, token, method="GET", payload=None):
        if "/pulls?" in url:
            return [pull]
        return pull

    monkeypatch.setenv("GITHUB_REPOSITORY", "VforVitorio/F1-StratLab")
    monkeypatch.setenv("GH_TOKEN", "test-token")
    monkeypatch.setenv("GITHUB_RUN_ID", "123")
    monkeypatch.setattr(policy, "_github_request", fake_request)
    monkeypatch.setattr(
        policy, "_render_gfm", lambda body, repository, token: _rendered_body("dev")
    )
    monkeypatch.setattr(policy, "_publish_status", lambda *args: published.append(args))

    result = policy._run_api_check(
        Namespace(
            pr_number=10,
            event_file=None,
            expected_base_ref="dev",
            expected_head_sha="pr-head",
        )
    )

    assert result == 0
    assert published[-1][5].startswith("body:")
    output = capsys.readouterr().out
    assert "body:" not in output
    assert "private body marker" not in output


def test_api_error_does_not_log_the_response_body(monkeypatch, capsys) -> None:
    pull = {
        "number": 10,
        "state": "open",
        "body": "Original body",
        "user": {"login": "human", "id": 1},
        "base": {"ref": "dev", "sha": "base-head"},
        "head": {
            "sha": "pr-head",
            "ref": "feature",
            "repo": {"full_name": "VforVitorio/F1-StratLab", "id": 5},
        },
    }

    def fake_request(url, token, method="GET", payload=None):
        if method == "POST":
            return {}
        if "/pulls?" in url:
            return [pull]
        return pull

    def fail_with_sensitive_response(*args, **kwargs):
        raise RuntimeError("Bearer secret-response-body")

    monkeypatch.setenv("GITHUB_REPOSITORY", "VforVitorio/F1-StratLab")
    monkeypatch.setenv("GH_TOKEN", "test-token")
    monkeypatch.setattr(policy, "_github_request", fake_request)
    monkeypatch.setattr(policy, "_render_gfm", fail_with_sensitive_response)

    result = policy._run_api_check(
        Namespace(
            pr_number=10,
            event_file=None,
            expected_base_ref="dev",
            expected_head_sha="pr-head",
        )
    )

    assert result == 2
    assert "secret-response-body" not in capsys.readouterr().err
