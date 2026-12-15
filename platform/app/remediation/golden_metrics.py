from __future__ import annotations

import re
from collections import Counter
from collections.abc import Iterable

import pypandoc
from rapidfuzz import fuzz, process
from rapidfuzz.distance import Levenshtein

from app.remediation.accuracy import readable_text

_LABEL = re.compile(r"^[ \t]*(\d+\.|\(?[a-z]+\)|[a-z]\.)", re.MULTILINE)
_SEPARATOR = re.compile(r"^\s*\|?\s*:?-+:?\s*(\|\s*:?-+:?\s*)*\|?\s*$")


def _errors(golden, output) -> dict[str, int]:
    return Counter(op.tag for op in Levenshtein.editops(golden, output))


def _rate(errors: int, golden_len: int, output_len: int) -> float:
    if golden_len == 0:
        if output_len:
            raise ValueError("Golden text is empty but output is not. Check the golden page label.")
        return 0.0
    return errors / golden_len


def cer(golden: str, output: str) -> dict:
    g, o = readable_text(golden), readable_text(output)
    e = _errors(g, o)
    return {
        "cer": _rate(sum(e.values()), len(g), len(o)),
        "substitutions": e["replace"],
        "deletions": e["delete"],
        "insertions": e["insert"],
    }


def wer(golden: str, output: str) -> float:
    g, o = readable_text(golden).split(), readable_text(output).split()
    return _rate(sum(_errors(g, o).values()), len(g), len(o))


def numbering_retention(golden: str, output: str) -> float:
    labels = _LABEL.findall(golden)
    if not labels:
        return 1.0
    return sum((Counter(labels) & Counter(_LABEL.findall(output))).values()) / len(labels)


def reading_order_distance(golden_blocks: list[str], output_blocks: list[str]) -> float:
    golden = [readable_text(b) for b in golden_blocks]
    if not golden:
        return float(bool(output_blocks))
    order = [process.extractOne(readable_text(b), golden, scorer=fuzz.ratio)[2] for b in output_blocks]
    return Levenshtein.normalized_distance(list(range(len(golden))), order)


def flag_scores(pages: Iterable[int], flags_by_page: dict[int, int], defects_by_page: dict[int, int]) -> dict:
    pages = list(pages)
    flags = sum(flags_by_page.values())
    defects = sum(defects_by_page.values())
    true_positives = sum(min(flags_by_page.get(p, 0), defects_by_page.get(p, 0)) for p in pages)
    clean = [p for p in pages if not defects_by_page.get(p, 0)]
    flagged_clean = sum(1 for p in clean if flags_by_page.get(p, 0))
    return {
        "precision": _ratio(true_positives, flags),
        "recall": _ratio(true_positives, defects),
        "false_flag_rate_clean_pages": _ratio(flagged_clean, len(clean)),
        "flag_rate": _ratio(flags, len(pages)),
    }


def _ratio(part: int, whole: int) -> float:
    return part / whole if whole else 0.0


def table_cells(md: str) -> list[list[str]]:
    lines = [line.strip() for line in md.splitlines() if "|" in line]
    if not any(_SEPARATOR.match(line) for line in lines):
        raise ValueError("No Markdown pipe table found. Provide a header row, a --- separator row, and body rows.")
    return [
        [readable_text(cell) for cell in line.removeprefix("|").removesuffix("|").split("|")]
        for i, line in enumerate(lines)
        if not (i == 1 and _SEPARATOR.match(line))
    ]


def _edit_distance(a: list, b: list, sub, ins) -> float:
    prev = [0.0]
    for y in b:
        prev.append(prev[-1] + ins(y))
    for x in a:
        row = [prev[0] + ins(x)]
        for j, y in enumerate(b):
            row.append(min(prev[j] + sub(x, y), prev[j + 1] + ins(x), row[j] + ins(y)))
        prev = row
    return prev[-1]


def _table_similarity(golden_md: str, output_md: str, with_text: bool) -> float:
    golden, output = table_cells(golden_md), table_cells(output_md)

    def cell_sub(a: str, b: str) -> float:
        return Levenshtein.normalized_distance(a, b) if with_text else 0.0

    def row_sub(a: list[str], b: list[str]) -> float:
        return _edit_distance(a, b, cell_sub, lambda _: 1)

    distance = _edit_distance(golden, output, row_sub, lambda row: 1 + len(row))

    def nodes(rows: list[list[str]]) -> int:
        return 1 + sum(1 + len(row) for row in rows)

    return 1 - distance / max(nodes(golden), nodes(output))


def teds(golden_md: str, output_md: str) -> float:
    return _table_similarity(golden_md, output_md, with_text=True)


def teds_s(golden_md: str, output_md: str) -> float:
    return _table_similarity(golden_md, output_md, with_text=False)


def mathml_to_latex(mathml: str) -> str:
    return pypandoc.convert_text(mathml, "latex", format="html")


def formula_match(golden_mathml: str, output_mathml: str) -> float:
    golden, output = ("".join(mathml_to_latex(m).split()) for m in (golden_mathml, output_mathml))
    return 1 - Levenshtein.normalized_distance(golden, output)


def figure_placement(golden_blocks: list[dict], output_blocks: list[dict]) -> float:
    def positions(blocks: list[dict]) -> list[int]:
        out, text_before = [], 0
        for block in blocks:
            if block["type"] == "figure":
                out.append(text_before)
            else:
                text_before += 1
        return out

    golden, output = positions(golden_blocks), positions(output_blocks)
    if not golden:
        return float(not output)
    return sum(g == o for g, o in zip(golden, output, strict=False)) / len(golden)
