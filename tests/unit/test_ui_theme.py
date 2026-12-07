"""The UI components must be safe (HTML-escaped) and Markdown-safe (no blank lines / indentation)."""
import pytest

from ui import theme
from workflow.states import CandidateStatus


def test_user_text_is_escaped():
    evil = '<script>alert(1)</script>"'
    for out in (theme.quote(evil), theme.chips([evil]), theme.stat_card(evil, evil), theme.note(evil),
                theme.hero(evil, evil), theme.agent_banner("scout", evil, evil)):
        assert "<script>" not in out


def test_components_have_no_blank_lines_or_indentation():
    outs = [theme.hero("t", "s"), theme.agent_banner("scout", "n"), theme.status_badge("closed"),
            theme.score_pill(70), theme.criterion_row("Skills", 80, 40, "found"), theme.step_card("echo", "a", "b", False)]
    for out in outs:
        assert "\n" not in out


def test_every_status_has_a_style_and_label():
    for s in CandidateStatus:
        assert s.value in theme.STATUS_STYLE
        assert s.label in theme.status_badge(s.value)


@pytest.mark.parametrize("score,expected_border", [(90, "#3A7564"), (75, "#3A7564"), (60, "#DFBE8B"), (50, "#DFBE8B"), (10, "#8F5C64")])
def test_score_bands(score, expected_border):
    assert theme.score_band(score)[2] == expected_border


def test_uncertain_criterion_is_shown_as_not_assessed_not_zero():
    out = theme.criterion_row("Education", 0, 10, "uncertain")
    assert "not assessed" in out and "0/100" not in out


def test_palette_matches_colour_board():
    for hex_ in ("#DFBE8B", "#8F5C64", "#33091B", "#072D33", "#3A7564", "#9ABCAB"):
        assert hex_ in theme.PALETTE.values()


def test_queue_rows_cover_every_state_and_escape_names():
    for state in ("waiting", "scoring", "scored", "manual_review", "duplicate", "rejected", "error"):
        out = theme.queue_row("<b>x</b>.pdf", 12.5, state, "detail", 80)
        assert "<b>x</b>" not in out and "\n" not in out
    assert "Scored · 80" in theme.queue_row("a.pdf", 1, "scored", "", 80)
    assert "hl-spin" in theme.queue_row("a.pdf", 1, "scoring")


def test_tier_header_and_glass_hooks_exist():
    assert "JOB" in theme.tier_header("JOB").upper()
    assert 'div[class*="st-key-glass"]' in theme.CSS and "stFileUploaderDropzone" in theme.CSS
