from __future__ import annotations

import sys
import types
from types import SimpleNamespace

import pytest

from app.remediation import tracing
from app.remediation.quality import quality_scores

RAW = "<!-- page 1 -->\n\nthe plant grows in water\n\nit needs light"


def test_groundedness_is_one_when_every_draft_word_is_in_the_ocr_text_and_figures_do_not_count():
    draft = RAW + '\n\n![Fig. 1](images/a.png){alt="a green seedling next to a glass"}'
    assert quality_scores(RAW, draft, [], 0, 1)["text_groundedness"] == 1.0


def test_words_the_model_added_lower_groundedness():
    scores = quality_scores("one two three four", "one two three four five six", [], 0, 1)
    assert scores["text_groundedness"] == pytest.approx(4 / 6)
    assert scores["text_coverage"] == 1.0


def test_text_missing_from_the_draft_lowers_coverage():
    scores = quality_scores("one two three four", "one two", [], 0, 1)
    assert scores["text_coverage"] == 0.5
    assert scores["text_groundedness"] == 1.0


def test_alt_text_language_match_is_the_share_written_in_the_script_of_the_book():
    raw = "இது ஒரு தமிழ் புத்தகம் ஆகும்"
    alts = ["இந்த படம் ஒரு பழத்தைக் காட்டுகிறது", "This picture shows a fruit"]
    assert quality_scores(raw, raw, alts, 0, 1)["alt_text_language_match"] == 0.5
    assert quality_scores(raw, raw, alts[:1], 0, 1)["alt_text_language_match"] == 1.0


def test_review_flags_per_page():
    assert quality_scores(RAW, RAW, [], 6, 3)["review_flags_per_page"] == 2.0


def test_scores_that_cannot_be_measured_are_left_out():
    assert set(quality_scores("", "", [], 0, 1)) == {"review_flags_per_page"}
    assert "alt_text_language_match" not in quality_scores(RAW, RAW, [], 0, 1)


def _langfuse_with(monkeypatch, calls):
    client = SimpleNamespace(create_score=lambda **k: calls.append(k))
    module = types.ModuleType("langfuse")
    module.get_client = lambda: client
    monkeypatch.setitem(sys.modules, "langfuse", module)


def test_record_scores_sends_every_score_to_the_session_of_the_job(monkeypatch):
    calls = []
    _langfuse_with(monkeypatch, calls)
    monkeypatch.setattr(tracing, "_done", True)
    tracing.record_scores("job-1", {"text_groundedness": 0.9, "edit_accuracy": 0.8}, language="Tamil")
    assert calls == [
        {"name": "text_groundedness", "value": 0.9, "session_id": "job-1", "data_type": "NUMERIC", "metadata": {"language": "Tamil"}},
        {"name": "edit_accuracy", "value": 0.8, "session_id": "job-1", "data_type": "NUMERIC", "metadata": {"language": "Tamil"}},
    ]


def test_record_scores_does_nothing_when_tracing_is_off(monkeypatch):
    monkeypatch.delitem(sys.modules, "langfuse", raising=False)
    monkeypatch.setattr(tracing, "_done", False)
    tracing.record_scores("job-1", {"text_groundedness": 0.9})
    assert "langfuse" not in sys.modules
