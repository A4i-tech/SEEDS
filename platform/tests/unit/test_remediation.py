from __future__ import annotations

import json
from pathlib import Path

import pytest

pytest.importorskip("omni_ingest")

from app.remediation.detect_language import detect_language  # noqa: E402


def test_detect_language_identifies_indic_scripts():
    hindi_sample = "कबीर के दोहे बहुत प्रसिद्ध हैं। यह पाठ कक्षा 10 के लिए है।" * 5
    assert detect_language(hindi_sample) == "Hindi"

    tamil_sample = "தமிழ்நாடு அரசு பாடநூல் மற்றும் கல்வியியல் பணிகள் கழகம்" * 5
    assert detect_language(tamil_sample) == "Tamil"

    kannada_sample = "ಕರ್ನಾಟಕ ಸರ್ಕಾರ ಸಾರ್ವಜನಿಕ ಶಿಕ್ಷಣ ಇಲಾಖೆ" * 5
    assert detect_language(kannada_sample) == "Kannada"


def test_detect_language_identifies_english():
    english_sample = "Chapter 1: Nutrition in Plants. All living organisms require food."
    assert detect_language(english_sample) == "English"


def test_detect_language_handles_empty_or_whitespace():
    assert detect_language("") == "English"
    assert detect_language("   \n\t  ") == "English"


from app.remediation.render import render_remediation  # noqa: E402


def test_render_remediation_generates_all_artifacts(tmp_path):
    import base64

    png_bytes = base64.b64decode(
        "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNk+M9QDwADhgGAWjR9awAAAABJRU5ErkJggg=="
    )
    img_path = tmp_path / "img-1.bin"
    img_path.write_bytes(png_bytes)

    ctx = {
        "items": [
            {
                "id": "page-1",
                "content": "# Raw Heading\n\nSome text on page 1",
                "metadata": {
                    "kind": "page",
                    "page": 1,
                    "remediation": {
                        "blocks": [
                            {"type": "heading", "level": 1, "text": "Clean Heading"},
                            {"type": "paragraph", "text": "Accessible paragraph text"},
                            {"type": "figure", "image_id": "img-1", "text": ""},
                            {"type": "table", "header": ["Col A", "Col B"], "rows": [["1", "2"]]},
                        ],
                        "removed_artifacts": [{"kind": "page_number", "value": "1"}],
                    },
                    "verified": {
                        "corrections": [{"found": "teh", "corrected": "the", "fault": "other", "certain": True}],
                    },
                },
            },
            {
                "id": "img-1",
                "metadata": {
                    "kind": "image",
                    "page": 1,
                    "content_path": str(img_path),
                    "accessibility": {
                        "kind": "diagram",
                        "alt_text": "A simple pixel diagram",
                        "observed_result": "Shows test diagram output",
                        "review_needed": False,
                    },
                },
            },
        ]
    }

    out_dir = tmp_path / "artifacts"
    res = render_remediation(ctx, out_dir)

    assert (out_dir / "raw.md").exists()
    assert (out_dir / "raw.corrected.remediated.md").exists()
    assert (out_dir / "raw.findings.jsonl").exists()
    assert (out_dir / "raw.alt.jsonl").exists()
    assert (out_dir / "raw.corrected.remediation.jsonl").exists()
    assert (out_dir / "remediated.unresolved.jsonl").exists()
    assert (out_dir / "remediated.docx").exists()
    assert (out_dir / "remediated.tex").exists()
    assert (out_dir / "remediated.tex").read_text(encoding="utf-8").startswith("\\DocumentMetadata{tagged=true}")
    import shutil

    if shutil.which("soffice") or shutil.which("libreoffice"):
        assert (out_dir / "remediated.pdf").exists()

    md_content = (out_dir / "raw.corrected.remediated.md").read_text(encoding="utf-8")
    assert "# Clean Heading" in md_content
    assert "![A simple pixel diagram](images/" in md_content
    assert "| Col A | Col B |" in md_content

    assert res["pages"] == 1
    assert res["figures"] == 1
    assert res["findings"] == 1


class _StubBlob:
    def __init__(self):
        self.uploaded: dict[str, bytes] = {}

    async def upload_file(self, container, blob_name, data, content_type):
        self.uploaded[blob_name] = data.read() if hasattr(data, "read") else data
        return f"https://blob/{blob_name}"


@pytest.mark.asyncio
async def test_run_translation_uploads_translated_artifacts(monkeypatch, tmp_path):
    import app.remediation.translate as translate_mod

    translated = "translated heading and body"

    async def fake_run_pipeline(pipeline_path, resource, workspace, params, on_progress=None, timeout=None, *, job_id):
        return {"metadata": {"translated_text": translated}}

    def fake_compile(markdown, out_dir, out_docx, out_tex, resource_root=None):
        out_docx.write_bytes(b"stub-docx")
        out_tex.write_bytes(b"stub-tex")
        pdf_path = out_dir / "translated.pdf"
        pdf_path.write_bytes(b"stub-pdf")
        return pdf_path

    monkeypatch.setattr(translate_mod, "run_pipeline", fake_run_pipeline)
    monkeypatch.setattr(translate_mod, "compile_docx_tex_pdf", fake_compile)

    blob = _StubBlob()
    remediated_path = tmp_path / "remediated.md"
    remediated_path.write_bytes(b"original heading and body")
    urls = await translate_mod.run_translation(
        "job-1", remediated_path, "hi", "en", blob
    )

    assert set(urls) == {"translated_md", "translated_docx", "translated_tex", "translated_pdf"}
    assert blob.uploaded["textbook-remediation/job-1/translated.md"].decode("utf-8").strip() == translated


def _block_tree_assertion(expr_substring: str) -> str:
    import yaml

    yaml_path = Path(__file__).parents[2] / "app" / "remediation" / "textbook_remediation.yaml"
    doc = yaml.safe_load(yaml_path.read_text(encoding="utf-8"))
    block_step = next(
        s for s in doc["steps"]
        if s["agent"] == "safe_extract" and "block tree" in s["description"]
    )
    return next(a["expr"] for a in block_step["config"]["assertions"] if expr_substring in a["expr"])


def test_control_char_assertion_passes_clean_inline_math():
    import jq

    expr = _block_tree_assertion("\\u0000")
    good = {"blocks": [{"text": "△ABC ≅ △PQR, ∠ACP + ∠BCP = 180°"}]}
    assert jq.compile(expr).input_value(good).first() is True


def test_control_char_assertion_fails_on_control_bytes():
    import jq

    expr = _block_tree_assertion("\\u0000")
    bad = {"blocks": [{"text": "180^\x02"}]}
    assert jq.compile(expr).input_value(bad).first() is False


def _alt_text_assertion(expr_substring: str) -> str:
    import yaml

    yaml_path = Path(__file__).parents[2] / "app" / "remediation" / "textbook_remediation.yaml"
    doc = yaml.safe_load(yaml_path.read_text(encoding="utf-8"))
    alt_step = next(
        s for s in doc["steps"]
        if s["agent"] == "safe_extract" and "alt text" in s["description"]
    )
    return next(a["expr"] for a in alt_step["config"]["assertions"] if expr_substring in a["expr"])


def test_alt_text_control_char_assertion_passes_clean_unicode():
    import jq

    expr = _alt_text_assertion("\\u0000")
    good = {
        "alt_text": "A right triangle marked 90°",
        "observed_result": "",
        "visible_labels": [{"label": "A", "gloss": "vertex A", "points_at": "top-left corner"}],
    }
    assert jq.compile(expr).input_value(good).first() is True


def test_alt_text_control_char_assertion_fails_on_control_bytes():
    import jq

    expr = _alt_text_assertion("\\u0000")
    bad = {
        "alt_text": "The angle is 90\x00B4\x00",
        "observed_result": "",
        "visible_labels": [],
    }
    assert jq.compile(expr).input_value(bad).first() is False


def test_render_remediation_flags_unknown_figure_marker(tmp_path):
    ctx = {
        "items": [
            {
                "id": "page-1",
                "content": "text",
                "metadata": {
                    "kind": "page",
                    "page": 1,
                    "remediation": {
                        "blocks": [
                            {"type": "paragraph", "text": "text"},
                            {"type": "figure", "image_id": "img-unknown", "text": ""},
                        ],
                        "removed_artifacts": [],
                    },
                },
            },
        ],
    }
    res = render_remediation(ctx, tmp_path / "artifacts")
    unresolved = [
        json.loads(line)
        for line in (tmp_path / "artifacts" / "remediated.unresolved.jsonl").read_text(encoding="utf-8").splitlines()
    ]
    types = [u["type"] for u in unresolved]
    assert "missing_figure" in types
    assert res["unresolved"] == 1


def test_render_remediation_flags_a_garbled_block(tmp_path):
    ctx = {
        "items": [
            {
                "id": "page-1",
                "content": "text",
                "metadata": {
                    "kind": "page",
                    "page": 1,
                    "remediation": {
                        "blocks": [{"type": "paragraph", "text": "180^\x02"}],
                        "removed_artifacts": [],
                    },
                },
            },
        ],
    }
    render_remediation(ctx, tmp_path / "artifacts")
    unresolved = [
        json.loads(line)
        for line in (tmp_path / "artifacts" / "remediated.unresolved.jsonl").read_text(encoding="utf-8").splitlines()
    ]
    garbled = [u for u in unresolved if u["type"] == "garbled_text"]
    assert len(garbled) == 1
    assert garbled[0]["page"] == 1
    md_content = (tmp_path / "artifacts" / "raw.corrected.remediated.md").read_text(encoding="utf-8")
    assert "\x02" not in md_content


def test_render_remediation_flags_and_strips_garbled_figure_text(tmp_path):
    import base64

    png_bytes = base64.b64decode(
        "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNk+M9QDwADhgGAWjR9awAAAABJRU5ErkJggg=="
    )
    img_path = tmp_path / "img-1.bin"
    img_path.write_bytes(png_bytes)

    ctx = {
        "items": [
            {
                "id": "img-1",
                "metadata": {
                    "kind": "image",
                    "page": 1,
                    "content_path": str(img_path),
                    "accessibility": {
                        "kind": "diagram",
                        "alt_text": "The angle is 90\x00B4\x00",
                        "observed_result": "",
                        "visible_labels": [{"label": "A\x02", "gloss": "vertex A", "points_at": "corner"}],
                        "review_needed": False,
                    },
                },
            },
        ]
    }

    render_remediation(ctx, tmp_path / "artifacts")
    unresolved = [
        json.loads(line)
        for line in (tmp_path / "artifacts" / "remediated.unresolved.jsonl").read_text(encoding="utf-8").splitlines()
    ]
    garbled = [u for u in unresolved if u["type"] == "garbled_text"]
    assert len(garbled) == 2
    assert all(u["page"] == 1 and u["image_id"] == "img-1" for u in garbled)

    alt = json.loads((tmp_path / "artifacts" / "raw.alt.jsonl").read_text(encoding="utf-8").splitlines()[0])
    assert "\x00" not in alt["alt_text"]

    md_content = (tmp_path / "artifacts" / "raw.corrected.remediated.md").read_text(encoding="utf-8")
    assert "\x00" not in md_content


@pytest.mark.asyncio
async def test_run_translation_maps_source_language_name_to_code(monkeypatch, tmp_path):
    import app.remediation.translate as translate_mod

    captured_params = {}

    async def fake_run_pipeline(pipeline_path, resource, workspace, params, on_progress=None, timeout=None, *, job_id):
        captured_params["params"] = params
        return {"metadata": {"translated_text": "x"}}

    monkeypatch.setattr(translate_mod, "run_pipeline", fake_run_pipeline)
    monkeypatch.setattr(translate_mod, "compile_docx_tex_pdf", lambda *a, **k: None)

    md = tmp_path / "r.md"
    md.write_bytes(b"hi")

    await translate_mod.run_translation("job-1", md, "kn", "Hindi", _StubBlob())
    params = captured_params["params"]
    assert params["source_language"] == "hi"

    await translate_mod.run_translation("job-1", md, "kn", "auto", _StubBlob())
    params = captured_params["params"]
    assert params["source_language"] == "auto"

    with pytest.raises(ValueError, match="not supported for translation"):
        await translate_mod.run_translation("job-1", md, "kn", "Klingon", _StubBlob())


@pytest.mark.asyncio
async def test_run_translation_raises_clear_error_when_no_text(monkeypatch, tmp_path):
    import app.remediation.translate as translate_mod

    async def fake_run_pipeline(pipeline_path, resource, workspace, params, on_progress=None, timeout=None, *, job_id):
        return {"metadata": {"translated_text": None}}

    monkeypatch.setattr(translate_mod, "run_pipeline", fake_run_pipeline)

    blank, md = tmp_path / "blank.md", tmp_path / "r.md"
    blank.write_bytes(b"  \n")
    md.write_bytes(b"# text")

    with pytest.raises(ValueError, match="no text to translate"):
        await translate_mod.run_translation("job-1", blank, "hi", "en", _StubBlob())
    with pytest.raises(RuntimeError, match="no extractable text"):
        await translate_mod.run_translation("job-1", md, "hi", "en", _StubBlob())


@pytest.mark.asyncio
async def test_translate_agent_translates_figure_accessibility(monkeypatch):
    import uuid
    from unittest.mock import AsyncMock

    from omni_ingest.agent.enrichment import TranslateAgent
    from omni_ingest.core.model import ByteContent, KnowledgeItem, ResolvedResource, StepStatus
    from omni_ingest.core.pipeline import IngestionContext

    mock_translator = AsyncMock()
    mock_translator.translate = AsyncMock(
        return_value={
            "kind": "figure",
            "alt_text": "परीक्षण चित्र",
        }
    )

    class MockContextManager:
        async def __aenter__(self):
            return mock_translator

        async def __aexit__(self, *args):
            pass

    monkeypatch.setattr("omni_ingest.agent.enrichment.create_translator", lambda *args, **kwargs: MockContextManager())

    ctx = IngestionContext(
        resource=ResolvedResource(uri="", content=ByteContent()),
        metadata={
            "accessibility": {
                "kind": "figure",
                "alt_text": "Test diagram",
            },
        },
        items=[
            KnowledgeItem(
                id=uuid.UUID("00000000-0000-0000-0000-000000000001"),
                content=ByteContent.from_bytes(b"img_bytes"),
                metadata={"kind": "image"},
            )
        ],
    )

    agent = TranslateAgent(
        src=None,
        dst="hi",
        input=".metadata.accessibility",
        path=".metadata.accessibility",
    )
    result = await agent.run(ctx)
    assert result.status == StepStatus.SUCCESS
    assert ctx.metadata["accessibility"]["alt_text"] == "परीक्षण चित्र"


async def test_page_image_adds_one_item_per_page_linked_to_its_page_item():
    import uuid

    from omni_ingest.core.model import ByteContent, KnowledgeItem, ResolvedResource, StepStatus
    from omni_ingest.core.pipeline import IngestionContext

    from app.remediation.page_image import PageImageAgent

    pages = [
        KnowledgeItem(
            id=uuid.UUID(int=page),
            content=ByteContent.from_bytes(b"pdf%d" % page, content_type="application/pdf"),
            metadata={"page": page},
        )
        for page in (1, 2, 3)
    ]
    ctx = IngestionContext(resource=ResolvedResource(uri="", content=ByteContent()), items=list(pages))

    result = await PageImageAgent().run(ctx)

    assert result.status == StepStatus.SUCCESS
    assert len(ctx.items) == 6
    page_images = ctx.items[3:]
    assert [item.metadata["kind"] for item in page_images] == ["page_image"] * 3
    assert [(item.metadata["page"], item.metadata["page_item_id"]) for item in page_images] == [
        (page.metadata["page"], str(page.id)) for page in pages
    ]
    assert [await item.content.read(ctx) for item in page_images] == [b"pdf1", b"pdf2", b"pdf3"]


async def _parse_page_blocks(markdown):
    from omni_ingest.core.model import ByteContent, KnowledgeItem, ResolvedResource
    from omni_ingest.core.pipeline import IngestionContext

    from app.remediation.parse_page import ParsePageAgent

    page = KnowledgeItem(content=ByteContent.from_bytes(markdown.encode(), content_type="text/markdown"), metadata={"page": 1})
    ctx = IngestionContext(resource=ResolvedResource(uri="", content=ByteContent()), items=[page])
    await ParsePageAgent().run(ctx)
    return page.metadata["blocks"]


async def test_parse_page_heading_level_from_hashes():
    blocks = await _parse_page_blocks("### Nutrition in Plants\n\nPlants make food.")

    assert (blocks[0]["id"], blocks[0]["type"], blocks[0]["level"], blocks[0]["text"]) == (
        "b1",
        "heading",
        3,
        "Nutrition in Plants",
    )
    assert (blocks[1]["id"], blocks[1]["type"], blocks[1]["level"]) == ("b2", "paragraph", 0)


async def test_parse_page_list_items_keep_printed_numbers():
    blocks = await _parse_page_blocks("1. पहला\n2. दूसरा\n12. बारहवाँ")

    assert blocks[0]["type"] == "list"
    assert blocks[0]["items"] == ["1. पहला", "2. दूसरा", "12. बारहवाँ"]


async def test_parse_page_marker_becomes_figure_block_in_place():
    blocks = await _parse_page_blocks('Before\n\n<image id="abc-123"/>\n\nAfter')

    assert [(block["type"], block["image_id"]) for block in blocks] == [
        ("paragraph", ""),
        ("figure", "abc-123"),
        ("paragraph", ""),
    ]


async def test_parse_page_table_cells_are_verbatim_without_separator_row():
    blocks = await _parse_page_blocks("| नाम | ಮೌಲ್ಯ |\n|---|---|\n| ५ cm | 10.50 |\n| x | y |")

    assert blocks[0]["type"] == "table"
    assert blocks[0]["header"] == ["नाम", "ಮೌಲ್ಯ"]
    assert blocks[0]["rows"] == [["५ cm", "10.50"], ["x", "y"]]


async def test_parse_page_every_block_string_is_found_in_the_source():
    source = (
        "# Title\n\nSome text.\n\n- one\n- two\n\n| a | b |\n|---|---|\n| 1 | 2 |\n\n"
        '<image id="f1"/>\n\nClosing.'
    )

    blocks = await _parse_page_blocks(source)

    strings = []
    for block in blocks:
        strings += [block["text"], *block["items"], *block["header"], *(cell for row in block["rows"] for cell in row)]
        strings.append(block["image_id"])
    assert all(string in source for string in strings)
    assert [block["id"] for block in blocks] == ["b1", "b2", "b3", "b4", "b5", "b6"]


async def test_parse_page_empty_text_gives_no_blocks():
    assert await _parse_page_blocks("") == []


async def test_parse_page_heading_with_text_directly_under_it_splits_in_two():
    blocks = await _parse_page_blocks("# Title\nBody text here")

    assert [(block["type"], block["level"], block["text"]) for block in blocks] == [
        ("heading", 1, "Title"),
        ("paragraph", 0, "Body text here"),
    ]


async def test_parse_page_consecutive_markers_are_separate_figure_blocks():
    blocks = await _parse_page_blocks('<image id="a"/>\n<image id="b"/>')

    assert [(block["type"], block["image_id"]) for block in blocks] == [("figure", "a"), ("figure", "b")]


async def test_parse_page_figure_only_page_has_only_figure_blocks():
    blocks = await _parse_page_blocks('<image id="only"/>')

    assert [(block["id"], block["type"], block["image_id"], block["text"]) for block in blocks] == [
        ("b1", "figure", "only", "")
    ]


async def test_parse_page_table_without_separator_keeps_first_data_row():
    blocks = await _parse_page_blocks("| a | b |\n| 1 | 2 |\n| 3 | 4 |")

    assert blocks[0]["header"] == ["a", "b"]
    assert blocks[0]["rows"] == [["1", "2"], ["3", "4"]]


async def test_parse_page_one_line_table_has_header_and_no_rows():
    blocks = await _parse_page_blocks("| a | b |")

    assert (blocks[0]["type"], blocks[0]["header"], blocks[0]["rows"]) == ("table", ["a", "b"], [])


async def test_parse_page_ragged_table_keeps_each_row_as_printed():
    blocks = await _parse_page_blocks("| a | b | c |\n|---|---|---|\n| 1 | 2 |\n| 3 | 4 | 5 | 6 |")

    assert blocks[0]["rows"] == [["1", "2"], ["3", "4", "5", "6"]]


async def test_parse_page_numbered_captions_and_abbreviations_stay_paragraphs():
    blocks = await _parse_page_blocks("Fig. 1.2 Plant cell\nDr. Rao\nNo. 5")

    assert [block["type"] for block in blocks] == ["paragraph"]
    assert blocks[0]["text"] == "Fig. 1.2 Plant cell\nDr. Rao\nNo. 5"


def test_repair_image_markup_restores_syntax_and_original_paths():
    from app.remediation.translate import _repair_image_markup

    original = '![ಚಿತ್ರ](images/a_1_img.jpg "ಮೊದಲು")\n\nText\n\n![ಎರಡು](images/b_2_img.jpg)'
    translated = '! [Figure one] (Images/a_1_img.jpg "First")\n\nText\n\n! [Two] (Images/b_2_img.jpg)'

    repaired = _repair_image_markup(original, translated)

    assert repaired == '![Figure one](images/a_1_img.jpg "First")\n\nText\n\n![Two](images/b_2_img.jpg)'


def test_repair_image_markup_fails_when_translation_drops_a_figure():
    from app.remediation.translate import _repair_image_markup

    with pytest.raises(RuntimeError, match="number of figures from 2 to 1"):
        _repair_image_markup("![a](images/a.jpg)\n\n![b](images/b.jpg)", "! [a] (images/a.jpg)")


def test_repair_image_markup_keeps_each_caption_with_its_own_figure_when_reordered():
    from app.remediation.translate import _repair_image_markup

    original = "![a](images/a.jpg)\n\n![b](images/b.jpg)"
    translated = "![B cap](Images/b.jpg)\n\n![A cap](Images/a.jpg)"

    assert _repair_image_markup(original, translated) == "![B cap](images/b.jpg)\n\n![A cap](images/a.jpg)"


def test_repair_image_markup_fails_when_a_figure_path_is_not_in_the_source():
    from app.remediation.translate import _repair_image_markup

    with pytest.raises(RuntimeError, match="not in the source"):
        _repair_image_markup("![a](images/a.jpg)", "![a](images/z.jpg)")


def test_render_remediation_keeps_a_question_stem_above_its_options(tmp_path):
    blocks = [
        {"type": "list", "text": "The SI unit of temperature is", "items": ["Kelvin", "Joule"]},
        {"type": "list", "text": "- Heat\n- Cold", "items": ["Heat", "Cold"]},
        {"type": "list", "text": "Which of 2 and 3 is prime?", "items": ["2", "3"]},
    ]
    ctx = {
        "items": [
            {
                "id": "page-1",
                "content": "text",
                "metadata": {"kind": "page", "page": 1, "remediation": {"blocks": blocks, "removed_artifacts": []}},
            },
        ],
    }
    render_remediation(ctx, tmp_path / "artifacts")
    md = (tmp_path / "artifacts" / "raw.corrected.remediated.md").read_text(encoding="utf-8")
    assert "The SI unit of temperature is\n\n- Kelvin\n- Joule" in md
    assert md.count("Heat") == 1
    assert "Which of 2 and 3 is prime?\n\n- 2\n- 3" in md


async def _build_page(markdown, decisions, blocks=None):
    from omni_ingest.core.model import ByteContent, KnowledgeItem, ResolvedResource
    from omni_ingest.core.pipeline import IngestionContext

    from app.remediation.build_page import BuildPageAgent

    page = KnowledgeItem(content=ByteContent.from_bytes(markdown.encode(), content_type="text/markdown"), metadata={"page": 4})
    ctx = IngestionContext(resource=ResolvedResource(uri="", content=ByteContent()), items=[page])
    if blocks is None:
        from app.remediation.parse_page import ParsePageAgent

        await ParsePageAgent().run(ctx)
    else:
        page.metadata["blocks"] = blocks
    page.metadata["decisions"] = [
        {"id": i, "action": a, "reason": r, "label_of": rest[0] if rest else ""} for i, a, r, *rest in decisions
    ]
    await BuildPageAgent().run(ctx)
    return page.metadata


async def test_build_page_keep_copies_block_unchanged():
    metadata = await _build_page("# Title\n\nPlants make\nfood.", [("b1", "keep", ""), ("b2", "keep", "")])

    assert metadata["remediation"]["blocks"][1] == {
        "id": "b2",
        "type": "paragraph",
        "level": 0,
        "text": "Plants make\nfood.",
        "items": [],
        "header": [],
        "rows": [],
        "image_id": "",
        "review_needed": False,
        "review_reason": "",
    }
    assert metadata["remediation"]["removed_artifacts"] == []
    assert metadata["verified"] == {"corrections": []}


async def test_build_page_flag_keeps_block_with_review_fields():
    metadata = await _build_page("Plants maek food.", [("b1", "flag", "maek may be a letter error")])

    block = metadata["remediation"]["blocks"][0]
    assert block["text"] == "Plants maek food."
    assert block["review_needed"] is True
    assert block["review_reason"] == "maek may be a letter error"


async def test_build_page_drop_moves_block_to_removed_artifacts():
    metadata = await _build_page("Body text\n\nPage 12", [("b1", "keep", ""), ("b2", "drop", "page number")])

    assert [block["text"] for block in metadata["remediation"]["blocks"]] == ["Body text"]
    assert metadata["remediation"]["removed_artifacts"] == [{"kind": "page number", "value": "Page 12"}]


async def test_build_page_output_follows_source_order():
    metadata = await _build_page("First\n\nSecond", [("b2", "keep", ""), ("b1", "keep", "")])

    assert [block["text"] for block in metadata["remediation"]["blocks"]] == ["First", "Second"]


async def test_build_page_raises_when_a_block_has_no_decision():
    with pytest.raises(RuntimeError, match=r"Page 4.*b2.*no decision"):
        await _build_page("First\n\nSecond", [("b1", "keep", "")])


async def test_build_page_raises_on_repeated_or_unknown_id():
    with pytest.raises(RuntimeError, match=r"Page 4.*repeat.*b1"):
        await _build_page("First", [("b1", "keep", ""), ("b1", "drop", "x")])
    with pytest.raises(RuntimeError, match=r"Page 4.*unknown.*b9"):
        await _build_page("First", [("b1", "keep", ""), ("b9", "keep", "")])


async def test_build_page_raises_when_a_figure_marker_is_missing():
    with pytest.raises(RuntimeError, match=r"Page 4.*figure markers"):
        await _build_page('Before\n\n<image id="abc"/>', [("b1", "keep", ""), ("b2", "drop", "figure")])


_PARAGRAPH = {"id": "b1", "type": "paragraph", "level": 0, "text": "", "items": [], "header": [], "rows": [], "image_id": ""}


async def test_build_page_raises_when_text_is_not_in_the_source():
    block = {**_PARAGRAPH, "text": "Reworded"}
    with pytest.raises(RuntimeError, match=r"Page 4.*not in the OCR text"):
        await _build_page("Original", [("b1", "keep", "")], blocks=[block])


async def test_build_page_raises_when_kept_order_differs_from_source_order():
    first = {**_PARAGRAPH, "id": "b1", "text": "Second"}
    second = {**_PARAGRAPH, "id": "b2", "text": "First"}
    with pytest.raises(RuntimeError, match=r"Page 4.*out of source order"):
        await _build_page("First\n\nSecond", [("b1", "keep", ""), ("b2", "keep", "")], blocks=[first, second])


async def test_build_page_raises_on_unknown_action():
    with pytest.raises(RuntimeError, match=r"Page 4.*b1.*'Drop'"):
        await _build_page("Page 12", [("b1", "Drop", "page number")])


async def test_build_page_figure_only_page_keeps_markers_in_order():
    metadata = await _build_page('<image id="a"/>\n<image id="b"/>', [("b1", "keep", ""), ("b2", "keep", "")])

    assert [block["image_id"] for block in metadata["remediation"]["blocks"]] == ["a", "b"]


async def test_build_page_empty_page_gives_no_blocks():
    metadata = await _build_page("", [])

    assert metadata["remediation"]["blocks"] == []


@pytest.mark.parametrize(
    "text",
    [
        "தாவரங்கள் உணவைத் தயாரிக்கின்றன.\nஒளிச்சேர்க்கை க\u200dஷ க\u200cஷ 5 cm ஆழத்தில் நடைபெறுகிறது.",
        "पौधे भोजन बनाते हैं।\nक्\u200dष और क\u200cष 5 cm गहराई पर।",
        "গাছ খাবার তৈরি করে।\nর\u200dয এবং র\u200cয ৫ cm গভীরে।",
    ],
    ids=["tamil", "hindi", "bengali"],
)
async def test_build_page_indic_text_survives_render_remediation_unchanged(tmp_path, text):
    metadata = await _build_page(text, [("b1", "keep", "")])
    ctx = {"items": [{"id": "page-1", "content": text, "encoding": "utf-8", "metadata": {"kind": "page", **metadata}}]}

    render_remediation(ctx, tmp_path / "artifacts")

    md = (tmp_path / "artifacts" / "raw.corrected.remediated.md").read_text(encoding="utf-8")
    assert text in md


def test_v2_yaml_builds_a_pipeline_with_all_steps_registered():
    from omni_ingest.core.pipeline import create_pipeline_from_config, get_step_class

    from app.remediation import (  # noqa: F401
        build_page,
        decode_codes,
        detach_content,
        page_image,
        parse_page,
    )

    yaml_path = Path(__file__).parents[2] / "app" / "remediation" / "textbook_remediation_v2.yaml"
    runner = create_pipeline_from_config(yaml_path)

    names = [
        "page_chunking",
        "page_image",
        "ocr",
        "transform",
        "parse_page",
        "extract",
        "extract",
        "build_page",
        "decode_codes",
        "extract",
        "transform",
        "lineage",
        "detach_content",
    ]
    assert [type(step) for step in runner.steps] == [get_step_class(name) for name in names]


async def test_build_page_label_is_moved_into_the_figure_block_text():
    metadata = await _build_page(
        '<image id="a"/>\n\nFig. 5.3: A 15-cm scale\n\nBody text',
        [("b1", "keep", ""), ("b2", "keep", "", "b1"), ("b3", "keep", "")],
    )
    blocks = metadata["remediation"]["blocks"]
    assert [(b["type"], b["text"]) for b in blocks] == [("figure", "Fig. 5.3: A 15-cm scale"), ("paragraph", "Body text")]


async def test_build_page_label_above_the_figure_is_moved_too():
    metadata = await _build_page(
        'Fig. 5.3: A 15-cm scale\n\n<image id="a"/>',
        [("b1", "keep", "", "b2"), ("b2", "keep", "")],
    )
    blocks = metadata["remediation"]["blocks"]
    assert [(b["type"], b["text"], b["image_id"]) for b in blocks] == [("figure", "Fig. 5.3: A 15-cm scale", "a")]


async def test_build_page_two_labels_join_in_source_order():
    metadata = await _build_page(
        '<image id="a"/>\n\nFig. 1\n\nA ruler',
        [("b1", "keep", ""), ("b2", "keep", "", "b1"), ("b3", "keep", "", "b1")],
    )
    assert metadata["remediation"]["blocks"][0]["text"] == "Fig. 1\nA ruler"


async def test_build_page_raises_when_label_of_is_not_a_figure_on_the_page():
    with pytest.raises(RuntimeError, match=r"Page 4.*b2.*b1"):
        await _build_page("First\n\nSecond", [("b1", "keep", ""), ("b2", "keep", "", "b1")])
    with pytest.raises(RuntimeError, match=r"Page 4.*b2.*b9"):
        await _build_page('<image id="a"/>\n\nSecond', [("b1", "keep", ""), ("b2", "keep", "", "b9")])


async def test_build_page_raises_when_a_labelling_block_is_dropped():
    with pytest.raises(RuntimeError, match=r"Page 4.*b2"):
        await _build_page('<image id="a"/>\n\nFig. 1', [("b1", "keep", ""), ("b2", "drop", "caption", "b1")])


async def test_build_page_flagged_label_flags_the_figure_block():
    metadata = await _build_page(
        '<image id="a"/>\n\nFig. 1 Rulr',
        [("b1", "keep", ""), ("b2", "flag", "Rulr may be a letter error", "b1")],
    )
    figure = metadata["remediation"]["blocks"][0]
    assert (figure["review_needed"], figure["review_reason"]) == (True, "Rulr may be a letter error")


async def test_build_page_raises_when_a_list_is_marked_as_a_label():
    with pytest.raises(RuntimeError, match=r"Page 4.*b2"):
        await _build_page('<image id="a"/>\n\n1. Root\n2. Stem', [("b1", "keep", ""), ("b2", "keep", "", "b1")])


async def test_build_page_label_split_above_and_below_the_figure_joins_in_source_order():
    metadata = await _build_page(
        'Fig. 1\n\n<image id="a"/>\n\nA ruler',
        [("b1", "keep", "", "b2"), ("b2", "keep", ""), ("b3", "keep", "", "b2")],
    )
    assert [(b["type"], b["text"]) for b in metadata["remediation"]["blocks"]] == [("figure", "Fig. 1\nA ruler")]


async def test_build_page_label_after_the_next_paragraph_is_accepted():
    metadata = await _build_page(
        '<image id="a"/>\n\nBody text\n\nFig. 2: A tape',
        [("b1", "keep", ""), ("b2", "keep", ""), ("b3", "keep", "", "b1")],
    )
    assert [(b["type"], b["text"]) for b in metadata["remediation"]["blocks"]] == [
        ("figure", "Fig. 2: A tape"),
        ("paragraph", "Body text"),
    ]


def _decide_assertion():
    import yaml

    steps = yaml.safe_load((Path(__file__).parents[2] / "app" / "remediation" / "textbook_remediation_v2.yaml").read_text())["steps"]
    return next(s for s in steps if s.get("description", "").startswith("Decide for every block"))["config"]["assertions"][0]["expr"]


_PAGE_BLOCKS = {
    "metadata": {
        "blocks": [
            {"id": "b1", "type": "figure"},
            {"id": "b2", "type": "paragraph"},
            {"id": "b3", "type": "list"},
        ]
    }
}


@pytest.mark.parametrize(
    ("decisions", "valid"),
    [
        ([("b1", "keep", ""), ("b2", "drop", ""), ("b3", "flag", "")], True),
        ([("b1", "keep", ""), ("b2", "keep", "b1"), ("b3", "keep", "")], True),
        ([("b1", "drop", ""), ("b2", "keep", ""), ("b3", "keep", "")], False),
        ([("b1", "keep", ""), ("b2", "keep", "")], False),
        ([("b1", "keep", ""), ("b2", "keep", ""), ("b2", "keep", ""), ("b3", "keep", "")], False),
        ([("b1", "keep", ""), ("b2", "keep", "b3"), ("b3", "keep", "")], False),
        ([("b1", "keep", ""), ("b2", "keep", ""), ("b3", "keep", "b1")], False),
    ],
)
def test_v2_decide_assertion_accepts_only_decisions_build_page_can_use(decisions, valid):
    import jq

    output = [{"id": i, "action": a, "reason": "", "label_of": label} for i, a, label in decisions]
    assert jq.compile(_decide_assertion(), args={"item": _PAGE_BLOCKS}).input_value(output).first() is valid


def test_md_table_keeps_a_cell_beyond_the_header_width():
    from app.remediation import render

    assert "| 3 | 4 | 5 | 6 |" in render.md_table(["a", "b", "c"], [["3", "4", "5", "6"]])


def test_a_table_with_a_header_and_no_rows_renders_its_header(tmp_path):
    block = {"id": "b1", "type": "table", "level": 0, "text": "", "items": [], "header": ["Root", "Stem"], "rows": [], "image_id": ""}
    page = {"id": "page-1", "content": "x", "encoding": "utf-8", "metadata": {"kind": "page", "page": 1, "remediation": {"blocks": [block], "removed_artifacts": []}}}

    render_remediation({"items": [page]}, tmp_path / "artifacts")

    assert "| Root | Stem |" in (tmp_path / "artifacts" / "raw.corrected.remediated.md").read_text(encoding="utf-8")


async def _decode_codes(fmt, text):
    import io

    import numpy
    import zxingcpp
    from omni_ingest.core.model import ByteContent, KnowledgeItem, ResolvedResource
    from omni_ingest.core.pipeline import IngestionContext
    from PIL import Image

    from app.remediation.decode_codes import DecodeCodesAgent

    png = io.BytesIO()
    Image.fromarray(numpy.array(zxingcpp.write_barcode_to_image(zxingcpp.create_barcode(text, fmt)))).save(png, format="PNG")
    figure = KnowledgeItem(content=ByteContent.from_bytes(png.getvalue(), content_type="image/png"), metadata={"kind": "image"})
    ctx = IngestionContext(resource=ResolvedResource(uri="", content=ByteContent()), items=[figure])
    await DecodeCodesAgent().run(ctx)
    return figure.metadata["accessibility"]


async def test_decode_codes_replaces_a_qr_figure_alt_text_with_its_url():
    import zxingcpp

    access = await _decode_codes(zxingcpp.BarcodeFormat.QRCode, "https://example.org/a?id=1")
    assert access == {"alt_text": "QR code: https://example.org/a?id=1", "review_needed": False, "review_reason": ""}


async def test_decode_codes_labels_an_ean13_that_starts_with_978_as_an_isbn():
    import zxingcpp

    assert (await _decode_codes(zxingcpp.BarcodeFormat.EAN13, "9780786838653"))["alt_text"] == "ISBN: 9780786838653"


async def test_decode_codes_names_any_other_format_by_its_format():
    import zxingcpp

    assert (await _decode_codes(zxingcpp.BarcodeFormat.DataMatrix, "LOT 42"))["alt_text"] == "DataMatrix: LOT 42"


def test_v2_alt_text_step_selects_only_figures_without_decoded_alt_text():
    import jq
    import yaml

    steps = yaml.safe_load((Path(__file__).parents[2] / "app" / "remediation" / "textbook_remediation_v2.yaml").read_text())["steps"]
    foreach = next(s for s in steps if s.get("description", "").startswith("Write alt text"))["config"]["foreach"]
    doc = {
        "metadata": {"book": {"language": "English"}},
        "items": [
            {"id": "code", "metadata": {"kind": "image", "accessibility": {"alt_text": "QR code: x"}}},
            {"id": "drawing", "metadata": {"kind": "image"}},
        ],
    }
    assert [row["id"] for row in jq.compile(foreach).input_value(doc).all()] == ["drawing"]
