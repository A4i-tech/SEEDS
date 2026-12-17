from __future__ import annotations

import pypandoc
import pytest

from app.remediation.golden_metrics import (
    cer,
    figure_placement,
    flag_scores,
    formula_match,
    numbering_retention,
    reading_order_distance,
    teds,
    teds_s,
    wer,
)

try:
    pypandoc.get_pandoc_path()
    HAS_PANDOC = True
except OSError:
    HAS_PANDOC = False

TABLE = "| a | b |\n|---|---|\n| 1 | 2 |\n| 3 | 4 |"


def _math(body: str) -> str:
    return f'<math xmlns="http://www.w3.org/1998/Math/MathML">{body}</math>'


def test_cer_counts_substitutions_deletions_and_insertions():
    assert cer("abcd", "abxd") == {"cer": 0.25, "substitutions": 1, "deletions": 0, "insertions": 0}
    assert cer("abcd", "abd")["deletions"] == 1
    assert cer("abcd", "abcdef") == {"cer": 0.5, "substitutions": 0, "deletions": 0, "insertions": 2}
    assert cer("", "")["cer"] == 0.0


def test_wer_counts_word_errors():
    assert wer("a b c d", "a x c d") == 0.25


def test_numbering_retention_matches_label_by_occurrence():
    golden = "12. Intro\n(a) first\niv) second\na. third"
    output = "12. Intro\n(a) first\nb) second\na. third"
    assert numbering_retention(golden, output) == 0.75
    assert numbering_retention("plain text", "anything") == 1.0


def test_numbering_retention_ignores_extra_labels_and_penalizes_dropped():
    golden = "1. a\n2. b"
    assert numbering_retention(golden, "1. a\n2. b\n3. c") == 1.0
    assert numbering_retention(golden, "1. a") == 0.5


def test_reading_order_distance_is_zero_for_same_order_and_one_third_for_one_drop():
    golden = ["Alpha block", "Beta block", "Gamma block"]
    assert reading_order_distance(golden, golden) == 0.0
    assert round(reading_order_distance(golden, ["Alpha block", "Gamma block"]), 4) == 0.3333


def test_flag_scores_use_true_positives_capped_by_defects():
    flags = {1: 2, 2: 1, 3: 0}
    defects = {1: 1, 4: 1}
    scores = flag_scores([1, 2, 3, 4], flags, defects)
    assert round(scores["precision"], 4) == 0.3333
    assert scores["recall"] == 0.5
    assert scores["false_flag_rate_clean_pages"] == 0.5
    assert scores["flag_rate"] == 0.75
    assert round(flag_scores([1, 2, 3, 4, 5], flags, defects)["false_flag_rate_clean_pages"], 4) == 0.3333
    assert flag_scores([], {}, {}) == {
        "precision": 0.0,
        "recall": 0.0,
        "false_flag_rate_clean_pages": 0.0,
        "flag_rate": 0.0,
    }


def test_teds_identical_is_one():
    assert teds(TABLE, TABLE) == 1.0
    assert teds_s(TABLE, TABLE) == 1.0


def test_teds_wrong_cell_text_lowers_teds_only():
    output = TABLE.replace("| 4 |", "| 5 |")
    assert teds(TABLE, output) == 1 - 1 / 10
    assert teds_s(TABLE, output) == 1.0


def test_teds_dropped_row_lowers_both():
    output = "| a | b |\n|---|---|\n| 1 | 2 |"
    assert teds(TABLE, output) == 1 - 3 / 10
    assert teds_s(TABLE, output) == 1 - 3 / 10


def test_teds_dropped_head_row_lowers_both():
    output = "| a | b |\n|---|---|\n| 3 | 4 |"
    assert teds(TABLE, output) == 1 - 3 / 10
    assert teds_s(TABLE, output) == 1 - 3 / 10


def test_teds_keeps_dash_only_body_row():
    dashes = "| a | b |\n|---|---|\n| - | - |\n| 1 | 2 |"
    assert teds(dashes, dashes) == 1.0
    assert teds(dashes, "| a | b |\n|---|---|\n| 1 | 2 |") == 1 - 3 / 10


def test_teds_without_pipe_table_raises():
    with pytest.raises(ValueError, match="pipe table"):
        teds("plain text", TABLE)


@pytest.mark.skipif(not HAS_PANDOC, reason="pandoc not available")
def test_formula_match():
    frac = _math("<mfrac><mi>a</mi><mi>b</mi></mfrac>")
    other = _math("<mfrac><mi>a</mi><mi>c</mi></mfrac>")
    assert formula_match(frac, frac) == 1.0
    assert formula_match(frac, other) == 1 - 1 / 15


def test_figure_placement():
    text, fig = {"type": "paragraph"}, {"type": "figure"}
    assert figure_placement([text, fig, text], [text, fig, text]) == 1.0
    assert figure_placement([text, fig, fig, text], [fig, text, fig, text]) == 0.5
    assert figure_placement([text], [text]) == 1.0
    assert figure_placement([text], [text, fig]) == 0.0
    assert figure_placement([text, fig], [text]) == 0.0
