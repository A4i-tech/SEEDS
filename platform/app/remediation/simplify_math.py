from __future__ import annotations

import re

from omni_ingest.core.content import markdown_content, page_items, page_text
from omni_ingest.core.model import ResolvedResource, Step, StepResult, StepStatus
from omni_ingest.core.pipeline import IngestionContext, register_step

ENGINE_NAME = "simplify_math"

_DISPLAY = re.compile(r"\$\$(.+?)\$\$", re.DOTALL)
_INLINE = re.compile(r"(?<![\\$\d])\$(?=\S)([^$\n]+?)(?<=\S)\$(?!\d)")
_TOKEN = re.compile(r"\\([A-Za-z]+) ?|\\(.)|([{}^_&])|([^\\{}^_&])", re.DOTALL)
_ALIGNED = re.compile(r"\\(?:begin|end)\{aligned\}")
_LIST_MARKER = re.compile(r"[-+*]\s|\d+[.)]\s")
_LETTERS = {
    "pi": "π", "alpha": "α", "beta": "β", "gamma": "γ", "delta": "δ", "theta": "θ", "lambda": "λ", "mu": "μ",
    "rho": "ρ", "sigma": "σ", "omega": "ω", "Delta": "Δ", "Omega": "Ω", "Sigma": "Σ", "circ": "°", "angle": "∠",
    "triangle": "△", "%": "%", "quad": " ", ",": " ", ";": " ", "!": "", " ": " ", "left": "", "right": "",
}
_OPERATORS = {
    "times": "×", "div": "÷", "cdot": "·", "pm": "±", "leq": "≤", "le": "≤", "geq": "≥", "ge": "≥", "neq": "≠",
    "ne": "≠", "approx": "≈", "parallel": "∥", "perp": "⊥", "therefore": "∴", "because": "∵", "Rightarrow": "⇒",
    "rightarrow": "→",
}
_SUPERSCRIPT = dict(zip("0123456789+-=()n", "⁰¹²³⁴⁵⁶⁷⁸⁹⁺⁻⁼⁽⁾ⁿ", strict=True))
_SUBSCRIPT = dict(zip("0123456789+-=()", "₀₁₂₃₄₅₆₇₈₉₊₋₌₍₎", strict=True))
_FRACTIONS = {
    "1/2": "½", "1/3": "⅓", "2/3": "⅔", "1/4": "¼", "3/4": "¾", "1/5": "⅕", "2/5": "⅖", "3/5": "⅗", "4/5": "⅘",
    "1/6": "⅙", "5/6": "⅚", "1/8": "⅛", "3/8": "⅜", "5/8": "⅝", "7/8": "⅞",
}
_MIXED = re.compile(r"(\d)\s+(" + "|".join(_FRACTIONS.values()) + ")")
_PLAIN_OPERAND = re.compile(r"[^\s+\-−×÷=/]+")


class _Unsupported(Exception):
    pass


class _Parser:
    def __init__(self, latex: str) -> None:
        self._tokens = [
            f"\\{match.group(1) or match.group(2)}" if match.group(1) or match.group(2) else match.group(0)
            for match in _TOKEN.finditer(latex)
        ]
        self._at = 0

    def parse(self) -> str:
        out = []
        while self._at < len(self._tokens):
            out.append(self._term())
        return "".join(out)

    def _peek(self) -> str | None:
        return self._tokens[self._at] if self._at < len(self._tokens) else None

    def _take(self) -> str:
        token = self._tokens[self._at]
        self._at += 1
        return token

    def _group(self) -> str:
        while self._peek() == " ":
            self._take()
        if self._peek() != "{":
            return self._atom()
        self._take()
        out = []
        while self._peek() != "}":
            out.append(self._term())
        self._take()
        return "".join(out)

    def _term(self) -> str:
        out = self._atom() if self._peek() not in ("^", "_") else ""
        while self._peek() in ("^", "_"):
            marker, argument = self._take(), self._group()
            if marker == "^":
                out += _superscript(argument)
            elif argument and all(c in _SUBSCRIPT for c in argument):
                out += "".join(_SUBSCRIPT[c] for c in argument)
            else:
                raise _Unsupported(argument)
        return out

    def _atom(self) -> str:
        token = self._take()
        if not token.startswith("\\"):
            return token
        name = token[1:]
        if name == "frac":
            numerator, denominator = self._group(), self._group()
            if numerator.isdigit() and denominator.isdigit():
                return " " + _FRACTIONS.get(f"{numerator}/{denominator}", f"{numerator}/{denominator}")
            return f"{_operand(numerator)} / {_operand(denominator)}"
        if name == "sqrt":
            return "√" + _operand(self._group())
        if name == "text":
            return self._group()
        if name in _OPERATORS:
            return f" {_OPERATORS[name]} "
        if name in _LETTERS:
            return _LETTERS[name]
        raise _Unsupported(name)


def _superscript(argument: str) -> str:
    if argument == "°":
        return argument
    if argument and all(c in _SUPERSCRIPT for c in argument):
        return "".join(_SUPERSCRIPT[c] for c in argument)
    return f"^({argument})"


def _operand(text: str) -> str:
    return text if _PLAIN_OPERAND.fullmatch(text) else f"({text})"


def _rows(latex: str) -> list[str] | None:
    try:
        rows = [
            _MIXED.sub(r"\1\2", re.sub(r"\s+", " ", _Parser(row.replace("&", "")).parse())).strip()
            for row in _ALIGNED.sub("", latex).split("\\\\")
            if row.strip()
        ]
    except (_Unsupported, IndexError):
        return None
    return rows if rows and not any(_LIST_MARKER.match(row) for row in rows) else None


def simplify_math(text: str) -> str:
    def display(match: re.Match[str]) -> str:
        rows = _rows(match.group(1))
        return "\n\n".join(rows) if rows else match.group(0)

    def inline(match: re.Match[str]) -> str:
        rows = _rows(match.group(1))
        return rows[0] if rows and len(rows) == 1 else match.group(0)

    return _INLINE.sub(inline, _DISPLAY.sub(display, text))


class SimplifyMathAgent(Step):
    async def run(self, ctx: IngestionContext[ResolvedResource]) -> StepResult:
        for page in page_items(ctx):
            text = await page_text(ctx, page)
            simplified = simplify_math(text)
            if simplified != text:
                page.content = markdown_content(page, simplified)
        return StepResult(status=StepStatus.SUCCESS, items=ctx.items)


register_step(ENGINE_NAME, SimplifyMathAgent)
