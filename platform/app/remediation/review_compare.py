from __future__ import annotations

import re

from rapidfuzz import fuzz, process

from app.remediation.accuracy import readable_text

_IMAGE_MARKER = re.compile(r"<image\b[^>]*>")
_LABEL = re.compile(r"^\s*(?:[-*+]\s+)?(\(?(?:\d+|[a-zA-Z]|[ivxlcdmIVXLCDM]+)[.)])\s+(?=\S)")
_MATCH_SCORE = 85
_MIN_CHARS = 4


def _split_label(line: str) -> tuple[str, str]:
    match = _LABEL.match(line)
    if not match:
        return "", line.strip()
    return re.sub(r"[().]", "", match.group(1)).lower(), line[match.end():].strip()


def _lines(markdown: str) -> list[str]:
    return [t for t in (readable_text(line) for line in markdown.splitlines()) if t]


def _block_units(blocks: list[dict]) -> list[tuple[int, str]]:
    units: list[tuple[int, str]] = []
    for n, block in enumerate(blocks):
        if block.get("type") == "figure":
            continue
        parts = [str(block.get("text") or ""), str(block.get("spoken") or "")]
        parts += [str(i) for i in block.get("items") or []]
        parts.append(" ".join(str(c) for c in block.get("header") or []))
        parts += [" ".join(str(c) for c in row) for row in block.get("rows") or []]
        for part in parts:
            units.extend((n, line) for line in _lines(part))
    return units


def _flag(page: int, kind: str, text: str, reason: str) -> dict:
    return {"page": page, "type": kind, "text": text[:200], "reason": reason, "needs_check": True}


def compare_pages(raw_md: str, blocks: list[dict], page: int, removed: list[dict] | None = None) -> list[dict]:
    units = _block_units(blocks)
    removed_bodies = [_split_label(line)[1] for artifact in removed or [] for line in _lines(str(artifact.get("value") or ""))]
    bodies = [_split_label(u)[1] for _, u in units]
    labelled_blocks = {n for n, u in units if _split_label(u)[0]}
    flags: list[dict] = []
    furthest = -1

    for line in _lines(_IMAGE_MARKER.sub("", raw_md)):
        label, body = _split_label(line)
        if len(body) < _MIN_CHARS:
            continue
        start = max(furthest, 0)
        hit = process.extractOne(body, bodies[start:], scorer=fuzz.partial_ratio, score_cutoff=_MATCH_SCORE)
        index = hit[2] + start if hit else None
        if hit is None:
            hit = process.extractOne(body, bodies, scorer=fuzz.partial_ratio, score_cutoff=_MATCH_SCORE)
            index = hit[2] if hit else None
        if hit is None:
            if removed_bodies and process.extractOne(body, removed_bodies, scorer=fuzz.partial_ratio, score_cutoff=_MATCH_SCORE):
                continue
            flags.append(_flag(page, "missing_content", line, "This text from the original page is not in the remediated page. Check the page image."))
            continue
        block, unit = units[index]
        unit_label = _split_label(unit)[0]
        if label and unit_label != label and (unit_label or block in labelled_blocks):
            flags.append(_flag(page, "numbering_difference", line, "The item number or letter is missing or changed in the remediated page. Check the page image."))
        if index < furthest:
            flags.append(_flag(page, "sequence_difference", line, "This text is in a different order in the remediated page. Check the page image."))
        furthest = max(furthest, index)

    return flags
