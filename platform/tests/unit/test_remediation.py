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
    assert '{alt="A simple pixel diagram"}' in md_content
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

    async def fake_run_pipeline(pipeline_path, resource, workspace, params, on_progress=None, timeout=None, *, job_id, resolver=None):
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
        "job-1", remediated_path, "hi", "en", blob, None
    )

    assert set(urls) == {"translated_md", "translated_docx", "translated_tex", "translated_pdf"}
    assert blob.uploaded["textbook-remediation/job-1/translated.md"].decode("utf-8").strip() == translated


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

    async def fake_run_pipeline(pipeline_path, resource, workspace, params, on_progress=None, timeout=None, *, job_id, resolver=None):
        captured_params["params"] = params
        return {"metadata": {"translated_text": "x"}}

    monkeypatch.setattr(translate_mod, "run_pipeline", fake_run_pipeline)
    monkeypatch.setattr(translate_mod, "compile_docx_tex_pdf", lambda *a, **k: None)

    md = tmp_path / "r.md"
    md.write_bytes(b"hi")

    await translate_mod.run_translation("job-1", md, "kn", "Hindi", _StubBlob(), None)
    params = captured_params["params"]
    assert params["source_language"] == "hi"

    await translate_mod.run_translation("job-1", md, "kn", "auto", _StubBlob(), None)
    params = captured_params["params"]
    assert params["source_language"] == "auto"

    with pytest.raises(ValueError, match="not supported for translation"):
        await translate_mod.run_translation("job-1", md, "kn", "Klingon", _StubBlob(), None)


@pytest.mark.asyncio
async def test_run_translation_raises_clear_error_when_no_text(monkeypatch, tmp_path):
    import app.remediation.translate as translate_mod

    async def fake_run_pipeline(pipeline_path, resource, workspace, params, on_progress=None, timeout=None, *, job_id, resolver=None):
        return {"metadata": {"translated_text": None}}

    monkeypatch.setattr(translate_mod, "run_pipeline", fake_run_pipeline)

    blank, md = tmp_path / "blank.md", tmp_path / "r.md"
    blank.write_bytes(b"  \n")
    md.write_bytes(b"# text")

    with pytest.raises(ValueError, match="no text to translate"):
        await translate_mod.run_translation("job-1", blank, "hi", "en", _StubBlob(), None)
    with pytest.raises(RuntimeError, match="no extractable text"):
        await translate_mod.run_translation("job-1", md, "hi", "en", _StubBlob(), None)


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


def _list_markdown(tmp_path, **fields):
    block = {"id": "b1", "type": "list", "level": 0, "text": "", "items": [], "header": [], "rows": [], "image_id": "", **fields}
    page = {"id": "page-1", "content": "x", "encoding": "utf-8", "metadata": {"kind": "page", "page": 1, "remediation": {"blocks": [block], "removed_artifacts": []}}}

    render_remediation({"items": [page]}, tmp_path / "artifacts")

    return (tmp_path / "artifacts" / "raw.corrected.remediated.md").read_text(encoding="utf-8")


def test_render_list_writes_one_marker_per_item(tmp_path):
    md = _list_markdown(tmp_path, items=["one", "two"], markers=["-", "-"], depths=[0, 0])

    assert "- one\n- two" in md
    assert "- - " not in md


def test_render_list_ordered_items_use_their_numbers_and_unordered_use_a_dash(tmp_path):
    md = _list_markdown(tmp_path, items=["Read", "first", "bullet"], markers=["4.", "1)", "•"], depths=[0, 0, 0])

    assert "4. Read\n1) first\n- bullet" in md


def test_render_list_indents_four_spaces_per_depth(tmp_path):
    md = _list_markdown(tmp_path, items=["Read", "first", "Which"], markers=["1.", "1.", "2."], depths=[0, 1, 0])

    assert "1. Read\n    1. first\n2. Which" in md


def test_render_list_without_markers_renders_as_before(tmp_path):
    md = _list_markdown(tmp_path, items=["one", "two"])

    assert "- one\n- two" in md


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


@pytest.mark.parametrize(
    "text",
    [
        "தாவரங்கள் உணவைத் தயாரிக்கின்றன.\nஒளிச்சேர்க்கை க\u200dஷ க\u200cஷ 5 cm ஆழத்தில் நடைபெறுகிறது.",
        "पौधे भोजन बनाते हैं।\nक्\u200dष और क\u200cष 5 cm गहराई पर।",
        "গাছ খাবার তৈরি করে।\nর\u200dয এবং র\u200cয ৫ cm গভীরে।",
    ],
    ids=["tamil", "hindi", "bengali"],
)
def test_render_remediation_keeps_indic_text_unchanged(tmp_path, text):
    block = {
        "id": "b1", "type": "paragraph", "level": 0, "text": text, "items": [], "header": [], "rows": [],
        "image_id": "", "markers": [], "depths": [], "review_needed": False, "review_reason": "",
    }
    metadata = {"kind": "page", "remediation": {"blocks": [block], "removed_artifacts": []}, "verified": {"corrections": []}}
    ctx = {"items": [{"id": "page-1", "content": text, "encoding": "utf-8", "metadata": metadata}]}

    render_remediation(ctx, tmp_path / "artifacts")

    md = (tmp_path / "artifacts" / "raw.corrected.remediated.md").read_text(encoding="utf-8")
    assert text in md


def test_yaml_builds_a_pipeline_with_all_steps_registered():
    from omni_ingest.core.pipeline import create_pipeline_from_config, get_step_class

    from app.remediation import detach_content  # noqa: F401

    yaml_path = Path(__file__).parents[2] / "app" / "remediation" / "textbook_remediation.yaml"
    runner = create_pipeline_from_config(yaml_path)

    names = [
        "page_chunking",
        "page_image",
        "ocr",
        "transform",
        "recover_figures",
        "extract",
        "drop_text_figures",
        "parse_page",
        "extract",
        "extract",
        "build_page",
        "decode_codes",
        "extract",
        "extract",
        "transform",
        "transform",
        "lineage",
        "detach_content",
    ]
    assert [type(step) for step in runner.steps] == [get_step_class(name) for name in names]


def _decide_assertions():
    import yaml

    steps = yaml.safe_load((Path(__file__).parents[2] / "app" / "remediation" / "textbook_remediation.yaml").read_text())["steps"]
    return next(s for s in steps if s.get("description", "").startswith("Decide for every block"))["config"]["assertions"]


def _decide_assertion():
    return _decide_assertions()[0]["expr"]


def test_decide_prompt_keeps_a_chapter_word_that_is_its_own_block():
    import yaml

    steps = yaml.safe_load((Path(__file__).parents[2] / "app" / "remediation" / "textbook_remediation.yaml").read_text())["steps"]
    prompt = next(s for s in steps if s.get("description", "").startswith("Decide for every block"))["config"]["prompt"]

    assert "even when the word and the number are\nseparate blocks" in prompt


_PAGE_BLOCKS = {
    "recovered": ["b1"],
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
        ([("b1", "keep", ""), ("b2", "keep", "")], False),
        ([("b1", "keep", ""), ("b2", "keep", ""), ("b2", "keep", ""), ("b3", "keep", "")], False),
        ([("b1", "keep", ""), ("b2", "keep", "b3"), ("b3", "keep", "")], True),
        ([("b1", "keep", ""), ("b2", "keep", ""), ("b3", "keep", "b1")], True),
        ([("b1", "keep", ""), ("b2", "keep", "missing"), ("b3", "keep", "")], False),
    ],
)
def test_decide_assertion_accepts_only_decisions_build_page_can_use(decisions, valid):
    import jq

    output = [{"id": i, "action": a, "reason": "", "label_of": label, "box_of": "", "after_of": "", "colour_use": "none", "colour_hint": ""} for i, a, label in decisions]
    assert jq.compile(_decide_assertion(), args={"item": _PAGE_BLOCKS}).input_value(output).first() is valid


@pytest.mark.parametrize(
    ("decisions", "valid"),
    [
        ([("b1", "keep", ""), ("b2", "keep", ""), ("b3", "keep", "b2")], True),
        ([("b1", "keep", "b2"), ("b2", "keep", ""), ("b3", "keep", "b1")], True),
        ([("b1", "keep", ""), ("b2", "keep", ""), ("b3", "keep", "missing")], False),
    ],
)
def test_decide_assertion_accepts_only_known_box_ids(decisions, valid):
    import jq

    output = [{"id": i, "action": a, "reason": "", "label_of": "", "box_of": box, "after_of": "", "colour_use": "none", "colour_hint": ""} for i, a, box in decisions]
    assert jq.compile(_decide_assertion(), args={"item": _PAGE_BLOCKS}).input_value(output).first() is valid


@pytest.mark.parametrize(
    ("drops", "valid"),
    [
        ({"b1": "drop"}, True),
        ({"b2": "drop"}, True),
        ({"b1": "keep"}, True),
    ],
)
def test_decide_assertion_lets_a_recovered_figure_be_dropped(drops, valid):
    import jq

    output = [{"id": i, "action": drops.get(i, "keep"), "reason": "", "label_of": "", "box_of": "", "after_of": "", "colour_use": "none", "colour_hint": ""} for i in ("b1", "b2", "b3")]
    assert jq.compile(_decide_assertion(), args={"item": _PAGE_BLOCKS}).input_value(output).first() is valid


def test_decide_assertion_rejects_dropping_a_figure_the_ocr_returned():
    import jq

    blocks = {"recovered": [], "metadata": _PAGE_BLOCKS["metadata"]}
    output = [{"id": i, "action": "drop" if i == "b1" else "keep", "reason": "", "label_of": "", "box_of": "", "after_of": "", "colour_use": "none", "colour_hint": ""} for i in ("b1", "b2", "b3")]
    assert jq.compile(_decide_assertion(), args={"item": blocks}).input_value(output).first() is False


@pytest.mark.parametrize(
    ("moves", "valid"),
    [
        ({"b1": "b2"}, True),
        ({"b1": "b3"}, True),
        ({"b1": ""}, True),
        ({"b1": "start"}, True),
        ({"b1": "b1"}, False),
        ({"b1": "missing"}, False),
        ({"b2": "b1"}, False),
    ],
)
def test_decide_assertion_lets_only_a_recovered_figure_follow_another_block(moves, valid):
    import jq

    output = [
        {"id": i, "action": "keep", "reason": "", "label_of": "", "box_of": "", "after_of": moves.get(i, ""), "colour_use": "none", "colour_hint": ""} for i in ("b1", "b2", "b3")
    ]
    assert jq.compile(_decide_assertion(), args={"item": _PAGE_BLOCKS}).input_value(output).first() is valid


def _colour_transform():
    import yaml

    steps = yaml.safe_load((Path(__file__).parents[2] / "app" / "remediation" / "textbook_remediation.yaml").read_text())["steps"]
    return next(s for s in steps if s.get("description", "").startswith("Use the alt text without colour words"))["config"]["value"]


def _apply_colour_transform(accessibility, check):
    import jq

    doc = {"items": [{"metadata": {"kind": "image", "accessibility": accessibility, "alt_text_check": check}}]}
    return jq.compile(_colour_transform()).input_value(doc).first()["items"][0]["metadata"]


def test_the_rewritten_alt_text_replaces_the_original_when_it_had_a_colour():
    metadata = _apply_colour_transform(
        {"alt_text": "A red line.", "review_needed": False, "review_reason": ""},
        {"had_colour": True, "alt_text": "A line labelled A.", "still_names_colour": False},
    )

    assert metadata["accessibility"] == {"alt_text": "A line labelled A.", "review_needed": False, "review_reason": ""}
    assert "alt_text_check" not in metadata


def test_the_original_alt_text_is_kept_when_it_had_no_colour_even_if_the_model_changed_it():
    metadata = _apply_colour_transform(
        {"alt_text": "A line labelled A.", "review_needed": False, "review_reason": ""},
        {"had_colour": False, "alt_text": "A line labelled A", "still_names_colour": False},
    )

    assert metadata["accessibility"]["alt_text"] == "A line labelled A."


def test_a_figure_is_flagged_when_the_rewritten_alt_text_still_names_a_colour():
    metadata = _apply_colour_transform(
        {"alt_text": "A red line.", "review_needed": False, "review_reason": ""},
        {"had_colour": True, "alt_text": "A red-labelled line.", "still_names_colour": True},
    )

    assert metadata["accessibility"]["review_needed"] is True
    assert metadata["accessibility"]["review_reason"] == "alt text may still name a colour"


def test_the_colour_flag_is_added_to_an_existing_review_reason():
    metadata = _apply_colour_transform(
        {"alt_text": "A red line.", "review_needed": True, "review_reason": "part of it is unreadable"},
        {"had_colour": True, "alt_text": "A red-labelled line.", "still_names_colour": True},
    )

    assert metadata["accessibility"]["review_reason"] == "part of it is unreadable; alt text may still name a colour"


def test_md_table_keeps_a_cell_beyond_the_header_width():
    from app.remediation import render

    assert "| 3 | 4 | 5 | 6 |" in render.md_table(["a", "b", "c"], [["3", "4", "5", "6"]])


def test_a_table_with_a_header_and_no_rows_renders_its_header(tmp_path):
    block = {"id": "b1", "type": "table", "level": 0, "text": "", "items": [], "header": ["Root", "Stem"], "rows": [], "image_id": ""}
    page = {"id": "page-1", "content": "x", "encoding": "utf-8", "metadata": {"kind": "page", "page": 1, "remediation": {"blocks": [block], "removed_artifacts": []}}}

    render_remediation({"items": [page]}, tmp_path / "artifacts")

    assert "| Root | Stem |" in (tmp_path / "artifacts" / "raw.corrected.remediated.md").read_text(encoding="utf-8")


def test_alt_text_step_selects_only_figures_without_decoded_alt_text():
    import jq
    import yaml

    steps = yaml.safe_load((Path(__file__).parents[2] / "app" / "remediation" / "textbook_remediation.yaml").read_text())["steps"]
    foreach = next(s for s in steps if s.get("description", "").startswith("Write alt text"))["config"]["foreach"]
    doc = {
        "metadata": {"book": {"language": "English"}},
        "items": [
            {"id": "code", "metadata": {"kind": "image", "accessibility": {"alt_text": "QR code: x"}}},
            {"id": "drawing", "metadata": {"kind": "image"}},
        ],
    }
    assert [row["id"] for row in jq.compile(foreach).input_value(doc).all()] == ["drawing"]


def _alt_text_assertions():
    import yaml

    steps = yaml.safe_load((Path(__file__).parents[2] / "app" / "remediation" / "textbook_remediation.yaml").read_text())["steps"]
    return next(s for s in steps if s.get("description", "").startswith("Write alt text"))["config"]["assertions"]


def _alt_text_is_accepted(alt_text):
    import jq

    output = {"alt_text": alt_text, "review_needed": False, "review_reason": ""}
    return all(jq.compile(a["expr"]).input_value(output).first() for a in _alt_text_assertions())


@pytest.mark.parametrize(
    "alt_text",
    [
        "A tape that looks like a disk.",
        "The hand appears to rest on a table.",
        "A bar that resembles a ruler.",
        "A shape similar to a circle.",
        "A disk approximately three times the width of the tape.",
        "A rod about 2 times as long as the tape.",
        "A rod ABOUT 2 TIMES as long as the tape.",
    ],
)
def test_alt_text_assertion_rejects_looks_like_wording(alt_text):
    assert not _alt_text_is_accepted(alt_text)


def test_alt_text_assertion_accepts_a_plain_description():
    assert _alt_text_is_accepted("A hand with five fingers spread flat on the edge of a table. The thumb is on the left.")
    assert _alt_text_is_accepted("A scale marked from 0 to 15 cm. Each division is 1 cm.")


_PNG = "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNk+M9QDwADhgGAWjR9awAAAABJRU5ErkJggg=="


def _figure_markdown(tmp_path, label, alt, kind="figure"):
    import base64

    image = tmp_path / "img-1.bin"
    image.write_bytes(base64.b64decode(_PNG))
    block = {"id": "b1", "type": "figure", "level": 0, "text": label, "items": [], "header": [], "rows": [], "image_id": "img-1"}
    page = {
        "id": "page-1",
        "content": "x",
        "encoding": "utf-8",
        "metadata": {"kind": "page", "page": 1, "remediation": {"blocks": [block], "removed_artifacts": []}},
    }
    figure = {
        "id": "img-1",
        "metadata": {"kind": "image", "page": 1, "content_path": str(image), "accessibility": {"kind": kind, "alt_text": alt}},
    }

    render_remediation({"items": [page, figure]}, tmp_path / "artifacts")

    return (tmp_path / "artifacts" / "raw.corrected.remediated.md").read_text(encoding="utf-8")


def test_render_figure_with_label_is_one_markdown_block_with_caption_and_alt(tmp_path):
    md = _figure_markdown(tmp_path, "Fig. 5.1: Use of handspan", "A hand on a table edge")
    import re

    assert re.search(r'^!\[Fig\. 5\.1: Use of handspan\]\(images/[^)]+\)\{alt="A hand on a table edge"\}$', md, re.MULTILINE)


def test_render_figure_label_is_not_repeated_as_a_paragraph(tmp_path):
    md = _figure_markdown(tmp_path, "Fig. 5.1: Use of handspan", "A hand on a table edge")
    assert md.count("Fig. 5.1: Use of handspan") == 1


def test_render_figure_without_label_uses_the_same_form_with_an_empty_label(tmp_path):
    import re

    md = _figure_markdown(tmp_path, "", "A hand on a table edge")
    assert re.search(r'^!\[\]\(images/[^)]+\)\{alt="A hand on a table edge"\}$', md, re.MULTILINE)


def test_render_figure_with_a_quote_in_alt_escapes_it(tmp_path):
    md = _figure_markdown(tmp_path, "Fig. 1", 'The word "scale" is printed')
    assert '{alt="The word \\"scale\\" is printed"}' in md


def test_render_figure_with_a_backslash_in_alt_escapes_it(tmp_path):
    md = _figure_markdown(tmp_path, "Fig. 1", "The path C:\\dir ends with a backslash\\")
    assert '{alt="The path C:\\\\dir ends with a backslash\\\\"}' in md


def test_render_figure_label_is_kept_as_text_when_the_figure_is_not_emitted(tmp_path):
    md = _figure_markdown(tmp_path, "Fig. 1: A seal", "ignored", kind="decorative")
    assert "Fig. 1: A seal" in md
    assert "images/" not in md


def test_render_lists_a_dropped_figure_in_the_unresolved_records(tmp_path):
    page = {
        "id": "page-1",
        "content": "x",
        "encoding": "utf-8",
        "metadata": {
            "kind": "page",
            "page": 3,
            "remediation": {"blocks": [], "removed_artifacts": []},
            "dropped_figures": [{"id": "fig-1", "reason": "only repeats the page text"}],
        },
    }

    render_remediation({"items": [page]}, tmp_path / "artifacts")

    records = [json.loads(line) for line in (tmp_path / "artifacts" / "remediated.unresolved.jsonl").read_text().splitlines()]
    assert [(r["page"], r["type"], r["reason"]) for r in records] == [(3, "dropped_figure", "only repeats the page text")]


def test_render_list_escapes_item_text_that_starts_like_a_list_marker(tmp_path):
    md = _list_markdown(tmp_path, items=["(i) first", "ii) second", "A. third", "plain"], markers=["1.", "1.", "-", "-"], depths=[0, 0, 0, 0])

    assert "1. \\(i) first\n1. ii\\) second\n- A\\. third\n- plain" in md


def test_a_figure_is_not_flagged_for_colour_when_the_original_alt_text_had_none():
    metadata = _apply_colour_transform(
        {"alt_text": "A grid of squares.", "review_needed": False, "review_reason": ""},
        {"had_colour": False, "alt_text": "A grid of squares.", "still_names_colour": True},
    )

    assert metadata["accessibility"]["review_needed"] is False
