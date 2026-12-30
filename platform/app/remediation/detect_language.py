from __future__ import annotations

import pycountry
from langdetect import DetectorFactory, LangDetectException, detect

from app.services.language_registry import SUPPORTED_LANGUAGES

DetectorFactory.seed = 0

_SAMPLE_CHARS = 10000

_CODE_TO_NAME: dict[str, str] = {lang["code"]: lang["name"] for lang in SUPPORTED_LANGUAGES}
_CODE_TO_NAME.update({"pa": "Punjabi", "or": "Odia"})

_NAME_TO_CODE: dict[str, str] = {name.lower(): code for code, name in _CODE_TO_NAME.items()}


def resolve_language(value: str) -> tuple[str, str] | None:
    cleaned = value.strip().lower()
    code = cleaned if cleaned in _CODE_TO_NAME else _NAME_TO_CODE.get(cleaned)
    if code:
        return code, _CODE_TO_NAME[code]
    try:
        language = pycountry.languages.lookup(cleaned)
    except LookupError:
        return None
    code = getattr(language, "alpha_2", language.alpha_3)
    return code, _CODE_TO_NAME.get(code, language.name)


def detect_language(text: str) -> str | None:
    lines = text.splitlines()
    try:
        return detect("\n".join(lines[:: len(text) // _SAMPLE_CHARS + 1])).partition("-")[0]
    except LangDetectException:
        return None
