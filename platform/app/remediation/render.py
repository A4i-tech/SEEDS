from __future__ import annotations

import functools
import hashlib
import io
import json
import logging
import re
import shutil
import subprocess
import tempfile
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path

import pypandoc
import pypdf
from docx import Document
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml import parse_xml
from docx.oxml.ns import nsdecls
from PIL import Image

from app.models.remediation_job import ArtifactName, artifact_filename
from app.remediation.review_compare import compare_pages

logger = logging.getLogger(__name__)

MIN_FIGURE_SIDE = 24
MAX_ASPECT = 8
REPEATED_ON_PAGES = 3


def md_table(header: list[str], rows: list[list[str]]) -> str:
    width = max([len(header), *(len(row) for row in rows)])
    header = list(header) + [""] * (width - len(header))
    lines = [
        "| " + " | ".join(str(c).replace("|", "\\|") for c in header) + " |",
        "| " + " | ".join("---" for _ in header) + " |",
    ]
    for row in rows:
        padded = list(row) + [""] * (width - len(row))
        lines.append("| " + " | ".join(str(c).replace("|", "\\|") for c in padded) + " |")
    return "\n".join(lines)


def _sniff_image_ext(raw: bytes) -> str | None:
    if raw[:3] == b"\xff\xd8\xff":
        return "jpg"
    if raw[:4] == b"\x89PNG":
        return "png"
    if raw[:3] == b"GIF":
        return "gif"
    if raw[:4] == b"RIFF" and raw[8:12] == b"WEBP":
        return "webp"
    return None


def as_jpeg(raw: bytes) -> tuple[bytes, str]:
    try:
        out = io.BytesIO()
        with Image.open(io.BytesIO(raw)) as image:
            image.convert("RGB").save(out, "JPEG", quality=85)
        return out.getvalue(), "jpg"
    except Exception:
        ext = _sniff_image_ext(raw)
        if ext is None:
            logger.error("Unrecognized image format (%d bytes); refusing to mislabel it", len(raw))
            raise
        return raw, ext


_HTML_COMMENT_RE = re.compile(r"<!--.*?-->", re.DOTALL)
_MATHML_RE = re.compile(r"(<math\b.*?</math>)(?:\s*<!--\s*spoken:\s*(.*?)\s*-->)?", re.DOTALL)
_TAG_RE = re.compile(r"<[^>]+>")


@functools.lru_cache(maxsize=512)
def _mathml_to_tex(mathml: str) -> str:
    return pypandoc.convert_text(mathml, "markdown+tex_math_dollars", format="html").strip()


def _math_to_text(match: re.Match[str]) -> str:
    tex = _mathml_to_tex(match.group(1))

    if "$" in tex:
        return tex

    return match.group(2) or " ".join(_TAG_RE.sub(" ", match.group(1)).split())


_UNLABELLED_FIGURE_RE = re.compile(r'^!\[\]\(([^)\s]+)\)\{alt="((?:[^"\\]|\\.)*)"\}$', re.MULTILINE)


def _alt_only_figure(match: re.Match) -> str:
    alt = re.sub(r'\\(["\\])', r"\1", match.group(2))
    return f"![{alt}]({match.group(1)})"


def markdown_to_format(
    text: str,
    to: str,
    out_path: Path,
    resource_root: Path | None = None,
    reference_docx: Path | None = None,
) -> None:
    text = _UNLABELLED_FIGURE_RE.sub(_alt_only_figure, _HTML_COMMENT_RE.sub("", _MATHML_RE.sub(_math_to_text, text)))
    extra_args = ["--standalone"]

    if resource_root is not None:
        extra_args.append(f"--resource-path={resource_root}")

    if reference_docx is not None:
        extra_args.append(f"--reference-doc={reference_docx}")

    pypandoc.convert_text(
        text,
        to,
        format="markdown+tex_math_dollars-raw_tex-raw_html",
        outputfile=str(out_path),
        extra_args=extra_args,
    )


_PAGE_FIELD = f'<w:fldSimple {nsdecls("w")} w:instr=" PAGE "><w:r><w:t>1</w:t></w:r></w:fldSimple>'


def add_page_numbers(docx_path: Path) -> None:
    document = Document(str(docx_path))
    if not document.sections:
        raise RuntimeError(f"{docx_path.name} has no section properties to hold a page number footer")
    footer = document.sections[0].footer.paragraphs[0]
    footer.alignment = WD_ALIGN_PARAGRAPH.CENTER
    footer._p.append(parse_xml(_PAGE_FIELD))
    document.save(str(docx_path))


_UNSAFE_LATEX_RE = re.compile(r"\\(input|include|write18)\b[^\n]*")
_IMAGE_MARKER = re.compile(r"<image\b[^>]*>")
_CONTROL_CHARS_RE = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")


def _scrub_latex_commands(text: str) -> str:
    return _UNSAFE_LATEX_RE.sub("", text)


def tag_tex_for_pdf_ua(tex_path: Path) -> None:
    if not tex_path.exists():
        return
    body = tex_path.read_text(encoding="utf-8")
    tex_path.write_text("\\DocumentMetadata{tagged=true}\n" + body, encoding="utf-8")


_PDF_UA_FILTER = (
    'pdf:writer_pdf_Export:{"UseTaggedPDF":{"type":"boolean","value":"true"},'
    '"PDFUACompliance":{"type":"boolean","value":"true"}}'
)


def _pdf_is_tagged(pdf_path: Path) -> bool:
    mark_info = pypdf.PdfReader(str(pdf_path)).trailer["/Root"].get("/MarkInfo")
    return bool(mark_info and mark_info.get("/Marked"))


def convert_docx_to_pdf(docx_path: Path, out_dir: Path) -> Path | None:
    soffice = shutil.which("soffice") or shutil.which("libreoffice")
    if not soffice:
        logger.warning("LibreOffice not found on PATH; no .pdf artifact for %s", docx_path)
        return None
    with tempfile.TemporaryDirectory() as profile_dir:
        proc = subprocess.Popen(
            [
                soffice, f"-env:UserInstallation={Path(profile_dir).as_uri()}", "--headless",
                "--convert-to", _PDF_UA_FILTER, "--outdir", str(out_dir), str(docx_path),
            ],
            stdout=subprocess.PIPE, stderr=subprocess.PIPE,
        )
        try:
            _, stderr = proc.communicate(timeout=120)
        except subprocess.TimeoutExpired:
            proc.kill()
            proc.communicate()
            logger.warning("PDF compilation timed out; no .pdf artifact for %s", docx_path)
            return None
    if proc.returncode != 0:
        logger.warning("PDF compilation failed; no .pdf artifact for %s: %s", docx_path, stderr.decode("utf-8", "replace"))
        return None
    pdf_path = out_dir / f"{docx_path.stem}.pdf"
    if not pdf_path.exists():
        return None
    try:
        tagged = _pdf_is_tagged(pdf_path)
    except Exception as exc:
        logger.error("Could not verify PDF/UA tagging on %s; rejecting it: %s", pdf_path, exc)
        pdf_path.unlink(missing_ok=True)
        return None
    if not tagged:
        logger.error("PDF/UA tagging did not apply to %s; rejecting the untagged PDF", pdf_path)
        pdf_path.unlink(missing_ok=True)
        return None
    return pdf_path


def compile_docx_tex_pdf(
    text: str,
    out_dir: Path,
    docx_path: Path,
    tex_path: Path,
    *,
    resource_root: Path | None = None,
    catch_errors: bool = False,
) -> Path | None:
    try:
        markdown_to_format(text, "docx", docx_path, resource_root=resource_root)
        add_page_numbers(docx_path)
    except Exception as exc:
        if not catch_errors:
            raise
        docx_path.unlink(missing_ok=True)
        raise RuntimeError(f"DOCX compilation failed: {exc}") from exc

    try:
        markdown_to_format(text, "latex", tex_path, resource_root=resource_root)
        tag_tex_for_pdf_ua(tex_path)
    except Exception as exc:
        if not catch_errors:
            raise
        logger.warning("LaTeX compilation failed; no .tex artifact for this run: %s", exc)
        tex_path.unlink(missing_ok=True)

    if docx_path.exists() and docx_path.stat().st_size > 0:
        return convert_docx_to_pdf(docx_path, out_dir)
    return None


@dataclass
class _Corpus:
    figures: dict[str, dict[str, object]] = field(default_factory=dict)
    pages: list[tuple[int, dict[str, object]]] = field(default_factory=list)
    raw_pages: list[tuple[int, str]] = field(default_factory=list)
    findings_records: list[dict[str, object]] = field(default_factory=list)
    alt_records: list[dict[str, object]] = field(default_factory=list)
    unresolved_records: list[dict[str, object]] = field(default_factory=list)


def _strip_garbled(
    text: str, records: list[dict[str, object]], page_num: int, image_id: str = ""
) -> str:
    if not _CONTROL_CHARS_RE.search(text):
        return text
    records.append(
        {
            "page": page_num,
            "type": "garbled_text",
            "text": text[:200],
            "reason": "The extracted text has control characters instead of readable symbols. Check the page image.",
            **({"image_id": image_id} if image_id else {}),
            "needs_check": True,
        }
    )
    return _CONTROL_CHARS_RE.sub("", text).strip()


def _bbox_points(meta: dict[str, object]) -> list[float] | None:
    bbox = meta.get("bbox")
    if not bbox:
        return None
    if meta.get("source") == "pdf":
        return [float(v) for v in bbox]
    dpi = (meta.get("page_dimensions") or {}).get("dpi")
    return [float(v) * 72 / dpi for v in bbox] if dpi else None


def _collect_image(
    item: dict[str, object], meta: dict[str, object], page_num: int, images_dir: Path, corpus: _Corpus
) -> None:
    content_path = meta.get("content_path")
    if not content_path:
        raise RuntimeError(f"Item {item.get('id')} has no content_path; detach_content did not run on it")
    raw_bytes = Path(str(content_path)).read_bytes()
    data, ext = as_jpeg(raw_bytes)

    access = meta.get("accessibility") or {}
    with Image.open(io.BytesIO(data)) as picture:
        width, height = picture.size

    item_id = str(item.get("id") or "")
    fname = f"{hashlib.md5(raw_bytes).hexdigest()[:12]}_{page_num}_img.{ext}"
    (images_dir / fname).write_bytes(data)

    labels = []
    for label in access.get("visible_labels") or []:
        labels.append(
            {
                "label": _strip_garbled(str(label.get("label", "")), corpus.unresolved_records, page_num, item_id),
                "gloss": _strip_garbled(str(label.get("gloss", "")), corpus.unresolved_records, page_num, item_id),
                "points_at": _strip_garbled(str(label.get("points_at", "")), corpus.unresolved_records, page_num, item_id),
            }
        )

    fig_data: dict[str, object] = {
        "file": fname,
        "image_name": fname,
        "src": f"images/{fname}",
        "page": page_num,
        "kind": "decorative" if min(width, height) < MIN_FIGURE_SIDE or max(width, height) > MAX_ASPECT * min(width, height) else "figure",
        "hash": hashlib.md5(raw_bytes).hexdigest(),
        "alt_text": _strip_garbled(str(access.get("alt_text", "")), corpus.unresolved_records, page_num, item_id),
        "observed_result": _strip_garbled(str(access.get("observed_result", "")), corpus.unresolved_records, page_num, item_id),
        "visible_labels": labels,
        "confidence": access.get("confidence", 1.0),
        "review_needed": bool(access.get("review_needed", False)),
        "review_reason": access.get("review_reason", ""),
    }
    corpus.figures[item_id] = fig_data
    corpus.alt_records.append(
        {
            "id": item_id,
            "page": page_num,
            "image_name": fname,
            "alt_text": fig_data["alt_text"],
            "observed_result": fig_data["observed_result"],
            "status": "described" if not fig_data["review_needed"] else "needs_check",
            "bbox_points": _bbox_points(meta),
        }
    )
    if fig_data["review_needed"]:
        corpus.unresolved_records.append(
            {
                "id": item_id,
                "page": page_num,
                "type": "unresolved_figure",
                "text": fig_data["alt_text"],
                "reason": fig_data["review_reason"] or "Needs manual check",
                "needs_check": True,
            }
        )


def _collect_page(
    item: dict[str, object], meta: dict[str, object], page_num: int, corpus: _Corpus
) -> None:
    raw_text = str(item.get("content") or "")
    if raw_text and item.get("encoding") != "base64":
        corpus.raw_pages.append((page_num, raw_text))

    rem = meta.get("remediation")
    if rem:
        corpus.pages.append((page_num, rem))

    for dropped in meta.get("dropped_figures") or []:
        corpus.unresolved_records.append(
            {"id": dropped["id"], "page": page_num, "type": "dropped_figure", "text": "", "reason": dropped["reason"], "needs_check": False}
        )

    ver = meta.get("verified") or {}
    for corr in ver.get("corrections") or []:
        corpus.findings_records.append({"page": page_num, **corr})


def _collect_corpus(ctx: dict[str, object], images_dir: Path) -> _Corpus:
    corpus = _Corpus()
    for item in ctx.get("items", []):
        meta = item.get("metadata") or {}
        page_num = int(meta.get("page") or 1)
        if meta.get("kind") == "image":
            _collect_image(item, meta, page_num, images_dir, corpus)
        else:
            _collect_page(item, meta, page_num, corpus)
    pages_of_hash: dict[str, set[int]] = {}
    for figure in corpus.figures.values():
        pages_of_hash.setdefault(str(figure["hash"]), set()).add(int(figure["page"]))
    for figure in corpus.figures.values():
        if len(pages_of_hash[str(figure["hash"])]) >= REPEATED_ON_PAGES:
            figure["kind"] = "decorative"
    corpus.raw_pages.sort(key=lambda p: p[0])
    corpus.pages.sort(key=lambda p: p[0])
    return corpus


class _MarkdownBuilder:
    def __init__(
        self,
        figures: dict[str, dict[str, object]],
        remediation_records: list[dict[str, object]],
        unresolved_records: list[dict[str, object]],
    ) -> None:
        self._figures = figures
        self._remediation_records = remediation_records
        self._unresolved_records = unresolved_records
        self._used_figures: set[str] = set()
        self._blocks: list[str] = []

    def figure_markdown(self, figure_id: str, label: str) -> str:
        fig = self._figures.get(figure_id)
        if not fig or figure_id in self._used_figures:
            return ""
        self._used_figures.add(figure_id)
        decorative = fig.get("kind") == "decorative"
        if decorative:
            self._remediation_records.append({"page": fig["page"], "rule": "decorative_figure", "image_id": figure_id, "image_name": fig["image_name"]})
        alt = "" if decorative else " ".join(str(fig["alt_text"]).split())
        caption = " ".join(label.split())
        quoted = alt.replace("\\", "\\\\").replace('"', '\\"')
        return f'![{caption}]({fig["src"]}){{alt="{quoted}"}}'

    def emit_figure(self, figure_id: str, label: str) -> bool:
        markdown = self.figure_markdown(figure_id, label)
        if markdown:
            self._blocks.append(markdown)
        return bool(markdown)

    def emit_block_figure(self, page_num: int, image_id: str, label: str) -> None:
        figure_id = "".join(image_id.split())
        if figure_id not in self._figures or figure_id in self._used_figures:
            figure_id = ""
        if not figure_id:
            self._unresolved_records.append({
                "page": page_num,
                "type": "missing_figure",
                "text": image_id,
                "reason": "The page text refers to a figure that was not extracted from the PDF. Check the page image.",
                "needs_check": True,
            })
        if not self.emit_figure(figure_id, label) and label:
            self.append(label)

    def start_page(self, page_num: int) -> None:
        self._blocks.append(f"<!-- page {page_num} -->")

    def append(self, text: str) -> None:
        self._blocks.append(text)

    def add_removed_artifact(self, page_num: int, artifact: dict[str, object]) -> None:
        self._remediation_records.append({"page": page_num, "rule": "removed_artifact", **artifact})

    def add_unresolved(self, record: dict[str, object]) -> None:
        self._unresolved_records.append(record)

    def add_remediation_record(self, record: dict[str, object]) -> None:
        self._remediation_records.append(record)

    def render_block(self, page_num: int, block: dict[str, object]) -> None:
        b_text = str(block.get("text") or "").strip()
        b_text = _strip_garbled(b_text, self._unresolved_records, page_num)
        if block.get("review_needed"):
            self._unresolved_records.append(
                {
                    "page": page_num,
                    "type": block.get("type"),
                    "text": b_text,
                    "reason": block.get("review_reason") or "Flagged in review",
                    "needs_check": True,
                }
            )
        if block.get("in_table_cell"):
            return
        renderer = BLOCK_RENDERERS.get(str(block.get("type") or ""))
        if renderer is not None:
            renderer(self, page_num, block, b_text)
        elif b_text:
            self._blocks.append(b_text)

    def emit_page_figures(self, page_num: int) -> None:
        for figure_id, fig in self._figures.items():
            if fig["page"] == page_num and figure_id not in self._used_figures:
                self.emit_figure(figure_id, "")

    def emit_remaining_figures(self) -> None:
        for figure_id in self._figures:
            if figure_id not in self._used_figures:
                self.emit_figure(figure_id, "")

    def body(self, fallback: str) -> str:
        return "\n\n".join(self._blocks) + "\n" if self._blocks else fallback + "\n"


def _render_heading(builder: _MarkdownBuilder, page_num: int, block: dict[str, object], b_text: str) -> None:
    if b_text:
        level = min(6, int(block.get("level") or 1))
        builder.append("#" * level + " " + b_text)


_LIST_MARKER_LOOKALIKE = re.compile(r"^(\(?)(\d+|[A-Za-z]|[ivxlcdm]+|[IVXLCDM]+)([.)])(?=\s)")


def _escape_marker(match: re.Match[str]) -> str:
    opening, label, closing = match.groups()
    return f"\\({label}{closing}" if opening else f"{label}\\{closing}"


def _render_list(builder: _MarkdownBuilder, page_num: int, block: dict[str, object], b_text: str) -> None:
    items = block.get("items") or []
    if items:
        repeats_items = [line.lstrip("-* ").strip() for line in b_text.splitlines()] == [str(i).strip() for i in items]

        if b_text and not repeats_items:
            builder.append(b_text)

        markers = block.get("markers") or ["-"] * len(items)
        depths = block.get("depths") or [0] * len(items)
        lines = [
            f"{'    ' * depth}{marker or '-'} {_LIST_MARKER_LOOKALIKE.sub(_escape_marker, item)}"
            for item, marker, depth in zip(items, markers, depths, strict=True)
        ]
        builder.append("\n\n".join(lines))
    elif b_text:
        builder.append(b_text)


def _attach_cell_figures(blocks: list[dict[str, object]]) -> None:
    tables = {str(block.get("id")): block for block in blocks if block.get("type") == "table"}
    for block in blocks:
        table = tables.get(str(block.get("table_of") or ""))
        if table is not None:
            table.setdefault("cell_figures", []).append(block)
            block["in_table_cell"] = True


def _render_table(builder: _MarkdownBuilder, page_num: int, block: dict[str, object], b_text: str) -> None:
    header = [str(c) for c in (block.get("header") or [])]
    rows = [[str(c) for c in row] for row in (block.get("rows") or [])]
    grid = ([header] if header else []) + rows
    for figure in block.get("cell_figures") or []:
        row, column = int(figure["row"]), int(figure["col"])
        if row >= len(grid):
            continue
        grid[row].extend([""] * (column + 1 - len(grid[row])))
        content = builder.figure_markdown("".join(str(figure["image_id"]).split()), "") if figure.get("image_id") else " ".join(str(figure.get("text") or "").split())
        grid[row][column] = f"{grid[row][column]} {content}".strip()
    if header:
        header, rows = grid[0], grid[1:]
    else:
        rows = grid
    builder.add_remediation_record({"page": page_num, "rule": "table_summary", "rows": len(rows)})
    cells = [cell.strip() for row in rows for cell in row if cell.strip()]
    if cells and (max(cells.count(cell) for cell in set(cells)) * 2 > len(cells) and len(cells) > 3 or any(set(cell) <= set("-•○●| ") for cell in cells)):
        builder.add_unresolved({"page": page_num, "type": "table", "text": cells[0][:80], "reason": "Most cells hold the same text or a placeholder, so the table may be invented. Check the page image.", "needs_check": True})
    if header or rows:
        builder.append(md_table(header, rows))
    else:
        builder.append("> Table structure found, cells unreadable. Needs manual entry.")


def _render_math(builder: _MarkdownBuilder, page_num: int, block: dict[str, object], b_text: str) -> None:
    mathml = str(block.get("mathml") or "").strip()
    spoken = str(block.get("spoken") or "").strip()
    if mathml.startswith("<math"):
        builder.append(mathml)
        if spoken:
            builder.append(f"<!-- spoken: {spoken} -->")
    elif spoken:
        builder.append(spoken)


def _render_figure(builder: _MarkdownBuilder, page_num: int, block: dict[str, object], b_text: str) -> None:
    builder.emit_block_figure(page_num, str(block.get("image_id") or ""), b_text)


BLOCK_RENDERERS: dict[str, Callable[[_MarkdownBuilder, int, dict[str, object], str], None]] = {
    "heading": _render_heading,
    "list": _render_list,
    "table": _render_table,
    "math": _render_math,
    "figure": _render_figure,
}


def _build_remediated_body(corpus: _Corpus, remediation_records: list[dict[str, object]], fallback: str) -> str:
    builder = _MarkdownBuilder(corpus.figures, remediation_records, corpus.unresolved_records)
    raw_by_page = dict(corpus.raw_pages)
    for page_num, rem in corpus.pages:
        builder.start_page(page_num)
        for artifact in rem.get("removed_artifacts") or []:
            if isinstance(artifact, dict):
                builder.add_removed_artifact(page_num, artifact)
        blocks = [b for b in rem.get("blocks") or [] if isinstance(b, dict)]
        if not _IMAGE_MARKER.sub("", raw_by_page.get(page_num, "")).strip():
            dropped = [b for b in blocks if b.get("type") != "figure" and str(b.get("text") or "").strip()]
            if dropped:
                corpus.unresolved_records.append({
                    "page": page_num,
                    "type": "invented_text",
                    "text": str(dropped[0].get("text"))[:200],
                    "reason": "OCR found no text on this page, so the generated text was removed. Check the page image.",
                    "needs_check": True,
                })
            blocks = [b for b in blocks if b.get("type") == "figure"]
        else:
            corpus.unresolved_records.extend(compare_pages(raw_by_page[page_num], blocks, page_num, rem.get("removed_artifacts", [])))
        _attach_cell_figures(blocks)
        for block in blocks:
            builder.render_block(page_num, block)
        builder.emit_page_figures(page_num)
    builder.emit_remaining_figures()
    return builder.body(fallback)


def _raw_body(corpus: _Corpus) -> str:
    return "\n\n".join(
        f"<!-- page {p} -->\n\n{text.strip()}" for p, text in corpus.raw_pages if text.strip()
    )


def _write_jsonl(path: Path, records: list[dict[str, object]]) -> None:
    path.write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in records), encoding="utf-8")


def _write_trails(out_dir: Path, corpus: _Corpus, remediation_records: list[dict[str, object]]) -> None:
    _write_jsonl(out_dir / artifact_filename(ArtifactName.FINDINGS), corpus.findings_records)
    _write_jsonl(out_dir / artifact_filename(ArtifactName.ALT), corpus.alt_records)
    _write_jsonl(out_dir / artifact_filename(ArtifactName.REMEDIATION), remediation_records)
    _write_jsonl(out_dir / artifact_filename(ArtifactName.UNRESOLVED), corpus.unresolved_records)


def _compile_artifacts(out_dir: Path, body: str) -> None:
    body = _scrub_latex_commands(body)
    docx_path = out_dir / artifact_filename(ArtifactName.DOCX)
    tex_path = out_dir / artifact_filename(ArtifactName.TEX)
    compile_docx_tex_pdf(body, out_dir, docx_path, tex_path, resource_root=out_dir, catch_errors=True)


def _metrics(corpus: _Corpus, remediation_records: list[dict[str, object]]) -> dict[str, object]:
    total_pages = max(len(corpus.pages), len(corpus.raw_pages), 1)
    return {
        "total_pages": total_pages,
        "processed_pages": total_pages,
        "diagrams_described": len(corpus.alt_records),
        "tables_fixed": len([r for r in remediation_records if r.get("rule") == "table_summary"]),
        "flagged_items_count": len(corpus.unresolved_records),
    }


def render_remediation(ctx: dict[str, object], out_dir: Path) -> dict[str, object]:
    out_dir.mkdir(parents=True, exist_ok=True)
    images_dir = out_dir / "images"
    images_dir.mkdir(parents=True, exist_ok=True)

    corpus = _collect_corpus(ctx, images_dir)
    raw_body = _raw_body(corpus)
    (out_dir / artifact_filename(ArtifactName.RAW)).write_text(raw_body + "\n", encoding="utf-8")

    remediation_records: list[dict[str, object]] = []
    remediated_body = _build_remediated_body(corpus, remediation_records, raw_body)
    (out_dir / artifact_filename(ArtifactName.REMEDIATED)).write_text(remediated_body, encoding="utf-8")
    (out_dir / artifact_filename(ArtifactName.CORRECTED)).write_text(remediated_body, encoding="utf-8")

    _write_trails(out_dir, corpus, remediation_records)
    _compile_artifacts(out_dir, remediated_body)

    total_pages = max(len(corpus.pages), len(corpus.raw_pages), 1)
    return {
        "metrics": _metrics(corpus, remediation_records),
        "pages": total_pages,
        "figures": len(corpus.figures),
        "findings": len(corpus.findings_records),
        "unresolved": len(corpus.unresolved_records),
    }
