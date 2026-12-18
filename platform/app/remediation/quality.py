from __future__ import annotations

import re
import unicodedata
from collections import Counter

from app.remediation.accuracy import readable_text

_FIGURE_LINE = re.compile(r"^!\[.*$", re.MULTILINE)


def _text(markdown: str) -> str:
    return readable_text(_FIGURE_LINE.sub("", markdown)).lower()


def _words(text: str) -> list[str]:
    return "".join(" " if unicodedata.category(c)[0] in "PS" else c for c in text).split()


def _script(text: str) -> str | None:
    letters = Counter(unicodedata.name(c, "?").split()[0] for c in text if c.isalpha())
    return letters.most_common(1)[0][0] if letters else None


def quality_scores(raw: str, draft: str, alt_texts: list[str], flagged: int, pages: int) -> dict[str, float]:
    scores = {"review_flags_per_page": flagged / pages}
    raw_text = _text(raw)
    raw_words, draft_words = _words(raw_text), _words(_text(draft))
    raw_vocabulary, draft_vocabulary = set(raw_words), set(draft_words)
    if raw_words and draft_words:
        scores["text_groundedness"] = sum(word in raw_vocabulary for word in draft_words) / len(draft_words)
        scores["text_coverage"] = sum(word in draft_vocabulary for word in raw_words) / len(raw_words)
    book = _script(raw_text)
    if alt_texts and book:
        scores["alt_text_language_match"] = sum(_script(alt) == book for alt in alt_texts) / len(alt_texts)
    return scores
