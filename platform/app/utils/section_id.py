import hashlib


def section_id(
    school_id: str,
    board: str | None,
    medium: str | None,
    grade: int | None,
    section: str,
    class_id: str,
) -> str:
    board = board or ""
    medium = medium or ""
    if grade is None:
        raw = f"seeds-class|{class_id}"
    else:
        raw = f"{school_id}|{board}|{medium}|{grade}|{section}"
    return "sec_" + hashlib.sha256(raw.encode("utf-8")).hexdigest()[:16]
