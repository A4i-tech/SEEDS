from __future__ import annotations

import json
import re
from pathlib import Path

import jq
import pytest
import yaml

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
    img_path = tmp_path / "img-1.bin"
    img_path.write_bytes(_png((64, 64)))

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

    img_path = tmp_path / "img-1.bin"
    img_path.write_bytes(_png((64, 64)))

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


def _list_markdown(tmp_path, **fields):
    block = {"id": "b1", "type": "list", "level": 0, "text": "", "items": [], "header": [], "rows": [], "image_id": "", **fields}
    page = {"id": "page-1", "content": "x", "encoding": "utf-8", "metadata": {"kind": "page", "page": 1, "remediation": {"blocks": [block], "removed_artifacts": []}}}

    render_remediation({"items": [page]}, tmp_path / "artifacts")

    return (tmp_path / "artifacts" / "raw.corrected.remediated.md").read_text(encoding="utf-8")


def test_render_list_writes_one_marker_per_item(tmp_path):
    md = _list_markdown(tmp_path, items=["one", "two"], markers=["-", "-"], depths=[0, 0])

    assert "- one\n\n- two" in md
    assert "- - " not in md


def test_render_list_ordered_items_use_their_numbers_and_unordered_use_a_dash(tmp_path):
    md = _list_markdown(tmp_path, items=["Read", "first", "bullet"], markers=["4.", "(a)", ""], depths=[0, 0, 0])

    assert "4. Read\n\n(a) first\n\n- bullet" in md


def test_render_list_indents_four_spaces_per_depth(tmp_path):
    md = _list_markdown(tmp_path, items=["Read", "first", "Which"], markers=["1.", "1.", "2."], depths=[0, 1, 0])

    assert "1. Read\n\n    1. first\n\n2. Which" in md


def test_render_list_without_markers_renders_as_before(tmp_path):
    md = _list_markdown(tmp_path, items=["one", "two"])

    assert "- one\n\n- two" in md


@pytest.mark.parametrize("markers", [["a.", "b."], ["(a)", "(b)"], ["(i)", "(ii)"], ["2.", "3."], ["(क)", "(ख)"]])
def test_render_list_writes_every_printed_label_as_printed(tmp_path, markers):
    md = _list_markdown(tmp_path, items=["one", "two"], markers=markers, depths=[0, 0])

    assert f"{markers[0]} one\n\n{markers[1]} two" in md


def test_a_list_with_devanagari_labels_gives_one_paragraph_per_item_in_pandoc(tmp_path):
    import pypandoc

    out = pypandoc.convert_text("(क) एक\n\n(ख) दो", "plain", format="markdown+tex_math_dollars-raw_tex-raw_html")

    assert out.strip() == "(क) एक\n\n(ख) दो"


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
    assert "The SI unit of temperature is\n\n- Kelvin\n\n- Joule" in md
    assert md.count("Heat") == 1
    assert "Which of 2 and 3 is prime?\n\n- 2\n\n- 3" in md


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
        "ocr",
        "transform",
        "recover_figures",
        "extract",
        "clean_figures",
        "parse_page",
        "place_by_layout",
        "extract",
        "extract",
        "transform",
        "extract",
        "extract",
        "transform",
        "transform",
        "build_page",
        "transform",
        "transform",
        "decode_codes",
        "extract",
        "transform",
        "extract",
        "transform",
        "extract",
        "transform",
        "aggregate_review_feedback",
        "transform",
        "lineage",
        "detach_content",
    ]
    assert [type(step) for step in runner.steps] == [get_step_class(name) for name in names]


def _png(size):
    import io

    from PIL import Image

    out = io.BytesIO()
    Image.new("RGB", size, "white").save(out, "PNG")
    return out.getvalue()


def _step(description_prefix):
    steps = yaml.safe_load((Path(__file__).parents[2] / "app" / "remediation" / "textbook_remediation.yaml").read_text())["steps"]
    return next(s for s in steps if s.get("description", "").startswith(description_prefix))


def _decide_assertions():
    return _step("Decide for every block")["config"]["assertions"]


def _decide_assertion():
    return _decide_assertions()[0]["expr"]


def test_decide_prompt_keeps_a_chapter_word_that_is_its_own_block():
    prompt = _step("Decide for every block")["config"]["prompt"]

    assert "even when the word and the number are\nseparate blocks" in prompt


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
    ("drops", "valid"),
    [
        ({"b1": "drop"}, False),
        ({"b2": "drop"}, True),
        ({"b1": "keep"}, True),
    ],
)
def test_decide_assertion_never_lets_a_figure_be_dropped(drops, valid):
    output = [{"id": i, "action": drops.get(i, "keep"), "reason": "", "label_of": "", "colour_use": "none", "colour_hint": ""} for i in ("b1", "b2", "b3")]
    assert jq.compile(_decide_assertion(), args={"item": _PAGE_BLOCKS}).input_value(output).first() is valid


def _list_label_step():
    return _step("Read the printed label of every list item from the page image")["config"]


_LIST_PAGE = {"metadata": {"blocks": [{"id": "b1", "type": "figure"}, {"id": "b2", "type": "paragraph"}, {"id": "b3", "type": "list", "items": ["one", "two"]}, {"id": "b4", "type": "list", "items": ["three"]}]}}


@pytest.mark.parametrize(
    ("ids", "valid"),
    [
        (["b3.0", "b3.1", "b4.0"], True),
        (["b4.0", "b3.1", "b3.0"], True),
        (["b3.0", "b3.1"], False),
        (["b3.0", "b3.1", "b4.0", "b4.1"], False),
        (["b3.0", "b3.0", "b4.0"], False),
        (["b2.0", "b3.0", "b3.1"], False),
    ],
)
def test_list_label_assertion_accepts_exactly_one_label_per_list_item(ids, valid):
    answer = [{"id": item_id, "label": "•"} for item_id in ids]
    expr = _list_label_step()["assertions"][0]["expr"]
    assert jq.compile(expr, args={"item": _LIST_PAGE}).input_value(answer).first() is valid


def test_list_label_step_falls_back_to_the_ocr_numbering_with_bullets_as_empty_labels():
    page = {"metadata": {"blocks": [{"id": "b1", "type": "paragraph"}, {"id": "b2", "type": "list", "markers": ["2.", "-", "(a)"], "items": ["x", "y", "z"]}]}}
    result = jq.compile(_list_label_step()["on_error"]).input_value(page).first()

    assert result == [{"id": "b2.0", "label": "2."}, {"id": "b2.1", "label": ""}, {"id": "b2.2", "label": "(a)"}]


def test_list_label_step_asks_about_every_item_of_the_pages_that_have_a_list():
    pages = {"items": [{"id": "p1", "metadata": {"blocks": [{"type": "paragraph"}]}}, {"id": "p2", "metadata": {"blocks": [{"id": "b1", "type": "list", "items": ["one", "two"]}]}}]}
    selected = jq.compile(_list_label_step()["foreach"]).input_value(pages).all()

    assert [item["id"] for item in selected] == ["p2"]
    assert selected[0]["entries"] == [{"id": "b1.0", "text": "one"}, {"id": "b1.1", "text": "two"}]


def _flags_from_the_judge(**judged):
    transform = _step("Flag an alt text the judge")["config"]["value"]
    existing = {"code": "alt_text", "step": "alt_text", "reason": "part of it is unreadable"}
    doc = {"items": [{"metadata": {"kind": "image", "accessibility": {"alt_text": "x", "flags": [existing], **judged}}}]}
    flags = jq.compile(transform).input_value(doc).first()["items"][0]["metadata"]["accessibility"]["flags"]
    return [flag["code"] for flag in flags]


@pytest.mark.parametrize(
    ("judged", "codes"),
    [
        ({"colour_words": [], "guess_words": []}, []),
        ({"colour_words": ["ಕೆಂಪು"], "guess_words": []}, ["alt_text_colour"]),
        ({"colour_words": [], "guess_words": ["लगता है"]}, ["alt_text_guess"]),
        ({"unchecked": True}, ["alt_text_unchecked"]),
    ],
)
def test_an_alt_text_is_flagged_for_what_the_judge_found(judged, codes):
    assert _flags_from_the_judge(**judged) == ["alt_text", *codes]


def _passes(prefix, output, alt_text, words=()):
    item = {"metadata": {"accessibility": {"alt_text": alt_text, "colour_words": list(words), "guess_words": []}}}
    return [jq.compile(assertion["expr"], args={"item": item}).input_value(output).first() for assertion in _step(prefix)["config"]["assertions"]]


@pytest.mark.parametrize(
    ("alt_text", "word", "found"),
    [
        ("A Red line.", "red", True),
        ("A line that looks like a disk.", "looks like", True),
        ("ऊपर लाल रेखा है।", "लाल", True),
        ("A measured line.", "red", False),
        ('A key printed "Red area".', "red", False),
        ("A line.", "", False),
    ],
)
def test_the_judge_may_only_list_words_the_alt_text_holds(alt_text, word, found):
    assert _passes("List the words", {"colour_words": [word], "guess_words": []}, alt_text) == [found]


@pytest.mark.parametrize(
    ("rewritten", "accepted"),
    [("A measured line.", True), ('A line printed "red".', True), ("A red line.", False), ("", False)],
)
def test_a_rewrite_is_accepted_only_without_the_words_the_judge_listed(rewritten, accepted):
    assert _passes("Rewrite an alt text", {"alt_text": rewritten}, "A red line.", ["red"])[0] is accepted


@pytest.mark.parametrize(
    ("rewritten", "kept"),
    [
        ('A side "AB" of 12 cm and a side of 2.5 cm.', True),
        ('A side "AB" of 12 cm and a shorter side.', False),
        ('A side of 12 cm and a side of 2.5 cm.', False),
        ('A side "AB" of 12 cm and a side of 2.5 cm, 3 in all.', False),
    ],
)
def test_a_rewrite_is_accepted_only_with_every_number_and_quoted_label(rewritten, kept):
    original = 'A red side "AB" of 12 cm and a side of 2.5 cm.'

    assert _passes("Rewrite an alt text", {"alt_text": rewritten}, original, ["red"])[1] is kept


@pytest.mark.parametrize(
    ("rewritten", "alt_text", "codes"),
    [("A line.", "A line.", ["alt_text", "alt_text_guess"]), ("", "A red line.", ["alt_text", "alt_text_colour", "alt_text_guess"])],
)
def test_a_rewrite_replaces_the_alt_text_and_its_flags_only_when_it_succeeds(rewritten, alt_text, codes):
    transform = _step("Use the rewritten alt text")["config"]["value"]
    flags = [{"code": "alt_text"}, {"code": "alt_text_colour"}, {"code": "alt_text_guess"}]
    doc = {"items": [{"metadata": {"accessibility": {"alt_text": "A red line.", "flags": flags}, "alt_text_check": {"alt_text": rewritten}}}]}

    metadata = jq.compile(transform).input_value(doc).first()["items"][0]["metadata"]

    assert metadata["accessibility"]["alt_text"] == alt_text
    assert [flag["code"] for flag in metadata["accessibility"]["flags"]] == codes
    assert "alt_text_check" not in metadata


def test_only_a_model_written_alt_text_is_judged_and_only_a_flagged_one_rewritten():
    def selected(prefix, items):
        return [item["id"] for item in jq.compile(_step(prefix)["config"]["foreach"]).input_value({"items": items}).all()]

    items = [
        {"id": "a", "metadata": {"kind": "image", "accessibility": {"alt_text": "x", "review_needed": False, "flags": [{"code": "alt_text_guess"}]}}},
        {"id": "code", "metadata": {"kind": "image", "accessibility": {"alt_text": "QR code", "flags": []}}},
        {"id": "c", "metadata": {"kind": "page"}},
    ]

    assert selected("List the words", items) == ["a"]
    assert selected("Rewrite an alt text", items) == []

    items[0]["metadata"]["accessibility"]["flags"] = [{"code": "alt_text_colour"}]

    assert selected("Rewrite an alt text", items) == ["a"]


@pytest.mark.parametrize(
    ("page", "dropped", "levels"),
    [(1, [], [1, 2]), (1, ["b3"], [2, 1]), (1, ["b30"], [1, 2]), (2, [], [2, 2])],
)
def test_only_the_first_kept_heading_of_page_1_stays_at_level_1(page, dropped, levels):
    transform = _step("Keep one top heading")["config"]["value"]
    blocks = [{"id": "b1", "type": "figure"}, {"id": "b3", "type": "heading", "level": 1}, {"id": "b4", "type": "heading", "level": 1}]
    decisions = [{"id": b["id"], "action": "drop" if b["id"] in dropped else "keep"} for b in blocks]
    doc = {"items": [{"metadata": {"page": page, "blocks": blocks, "decisions": decisions}}]}

    out = jq.compile(transform).input_value(doc).first()["items"][0]["metadata"]["blocks"]

    assert [b["level"] for b in out[1:]] == levels


def _flag_suggestions(blocks, proposals):
    transform = _step("Flag a block with the correction")["config"]["value"]
    doc = {"items": [{"metadata": {"proposals": proposals, "remediation": {"blocks": blocks}}}]}
    return jq.compile(transform).input_value(doc).first()["items"][0]["metadata"]["remediation"]["blocks"]


def _block(block_id, text="", items=(), reason=""):
    return {"id": block_id, "type": "paragraph", "text": text, "items": list(items), "flags": [{"code": "decision", "step": "build_page", "reason": reason}] if reason else []}


def _proposal(found, replacement, block_id="b1", confidence="high", print_reading=None):
    return {
        "block_id": block_id,
        "found": found,
        "replacement": replacement,
        "reason": "x",
        "print_reading": replacement if print_reading is None else print_reading,
        "misread_kind": "letter_or_sign",
        "confidence": confidence,
    }


_BOOK = [_block("b1", "एक प्रकार को रूलर और दूरी 100 cm"), _block("b2", "परकार से परकार बनाइए। The end.")]


def test_a_suggestion_whose_new_word_is_seen_twice_elsewhere_flags_the_block_and_keeps_its_text():
    blocks = _flag_suggestions(_BOOK, [_proposal("प्रकार को", "परकार को")])

    assert blocks[0]["flags"] == [{"code": "ocr_suggestion", "step": "ocr_suggestions", "reason": "OCR may differ from the print: प्रकार को -> परकार को"}]
    assert blocks[0]["text"] == _BOOK[0]["text"]
    assert blocks[1] == _BOOK[1]


def test_a_suggestion_is_added_after_an_existing_flag_and_found_in_a_list_item():
    blocks = _flag_suggestions(
        [{**_block("b1", "", ["a perimeter is sum"], "check"), "type": "list"}, _block("b2", "is the sum is the sum")],
        [_proposal("is sum", "is the sum")],
    )

    assert [flag["reason"] for flag in blocks[0]["flags"]] == ["check", "OCR may differ from the print: is sum -> is the sum"]


@pytest.mark.parametrize(
    "proposal",
    [
        _proposal("दूरी", "दरू ी"),
        _proposal("दूरी", "दू\u200dरी"),
        _proposal("100 cm", "1000 cm"),
        _proposal("The end.", "The end"),
        _proposal("Plants", "Plant", block_id="b2"),
        _proposal("प्रकार को", "परकार को", confidence="low"),
        _proposal("प्रकार को", "परकार को", print_reading="प्रकार को"),
        _proposal("प्रकार को", "प्रकार को"),
        _proposal("रूलर", "रूलरें"),
    ],
)
def test_a_suggestion_that_is_only_spacing_punctuation_digits_unseen_or_unverified_is_ignored(proposal):
    assert _flag_suggestions(_BOOK, [proposal]) == _BOOK


def test_md_table_keeps_a_cell_beyond_the_header_width():
    from app.remediation import render

    assert "| 3 | 4 | 5 | 6 |" in render.md_table(["a", "b", "c"], [["3", "4", "5", "6"]])


def test_a_table_with_a_header_and_no_rows_renders_its_header(tmp_path):
    block = {"id": "b1", "type": "table", "level": 0, "text": "", "items": [], "header": ["Root", "Stem"], "rows": [], "image_id": ""}
    page = {"id": "page-1", "content": "x", "encoding": "utf-8", "metadata": {"kind": "page", "page": 1, "remediation": {"blocks": [block], "removed_artifacts": []}}}

    render_remediation({"items": [page]}, tmp_path / "artifacts")

    assert "| Root | Stem |" in (tmp_path / "artifacts" / "raw.corrected.remediated.md").read_text(encoding="utf-8")


def test_alt_text_step_selects_only_figures_without_decoded_alt_text():
    foreach = _step("Write alt text")["config"]["foreach"]
    doc = {
        "metadata": {"book": {"language": "English"}},
        "items": [
            {"id": "code", "metadata": {"kind": "image", "accessibility": {"alt_text": "QR code: x"}}},
            {"id": "drawing", "metadata": {"kind": "image"}},
        ],
    }
    assert [row["id"] for row in jq.compile(foreach).input_value(doc).all()] == ["drawing"]


def _alt_text_assertions():
    return _step("Write alt text")["config"]["assertions"]


def _alt_text_is_accepted(alt_text):
    output = {"alt_text": alt_text, "review_needed": False, "review_reason": ""}
    return all(jq.compile(a["expr"]).input_value(output).first() for a in _alt_text_assertions())


def test_alt_text_assertion_accepts_a_plain_description():
    assert _alt_text_is_accepted("A hand with five fingers spread flat on the edge of a table. The thumb is on the left.")
    assert _alt_text_is_accepted("A scale marked from 0 to 15 cm. Each division is 1 cm.")


def _figure_markdown(tmp_path, label, alt, size=(64, 64)):
    image = tmp_path / "img-1.bin"
    image.write_bytes(_png(size))
    block = {"id": "b1", "type": "figure", "level": 0, "text": label, "items": [], "header": [], "rows": [], "image_id": "img-1"}
    page = {
        "id": "page-1",
        "content": "x",
        "encoding": "utf-8",
        "metadata": {"kind": "page", "page": 1, "remediation": {"blocks": [block], "removed_artifacts": []}},
    }
    figure = {
        "id": "img-1",
        "metadata": {"kind": "image", "page": 1, "content_path": str(image), "accessibility": {"alt_text": alt}},
    }

    render_remediation({"items": [page, figure]}, tmp_path / "artifacts")

    return (tmp_path / "artifacts" / "raw.corrected.remediated.md").read_text(encoding="utf-8")


def test_render_figure_with_label_is_one_markdown_block_with_caption_and_alt(tmp_path):
    md = _figure_markdown(tmp_path, "Fig. 5.1: Use of handspan", "A hand on a table edge")

    assert re.search(r'^!\[Fig\. 5\.1: Use of handspan\]\(images/[^)]+\)\{alt="A hand on a table edge"\}$', md, re.MULTILINE)


def test_render_figure_label_is_not_repeated_as_a_paragraph(tmp_path):
    md = _figure_markdown(tmp_path, "Fig. 5.1: Use of handspan", "A hand on a table edge")
    assert md.count("Fig. 5.1: Use of handspan") == 1


def test_render_figure_without_label_uses_the_same_form_with_an_empty_label(tmp_path):

    md = _figure_markdown(tmp_path, "", "A hand on a table edge")
    assert re.search(r'^!\[\]\(images/[^)]+\)\{alt="A hand on a table edge"\}$', md, re.MULTILINE)


def test_render_figure_with_a_quote_in_alt_escapes_it(tmp_path):
    md = _figure_markdown(tmp_path, "Fig. 1", 'The word "scale" is printed')
    assert '{alt="The word \\"scale\\" is printed"}' in md


def test_render_figure_with_a_backslash_in_alt_escapes_it(tmp_path):
    md = _figure_markdown(tmp_path, "Fig. 1", "The path C:\\dir ends with a backslash\\")
    assert '{alt="The path C:\\\\dir ends with a backslash\\\\"}' in md


@pytest.mark.parametrize("size", [(8, 8), (700, 20)])
def test_render_a_small_or_long_figure_keeps_its_alt_text(tmp_path, size):
    md = _figure_markdown(tmp_path, "Fig. 1", "A metre scale", size=size)

    assert 'alt="A metre scale"' in md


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

    assert "1. \\(i) first\n\n1. ii\\) second\n\n- A\\. third\n\n- plain" in md


def test_a_page_whose_decision_failed_gets_every_block_flagged_and_other_pages_are_untouched():
    value = _step("Flag every block")["config"]["value"]
    decided = {"id": "p1", "metadata": {"blocks": [{"id": "b1"}], "decisions": [{"id": "b1", "action": "keep"}]}}
    failed = {"id": "p2", "metadata": {"blocks": [{"id": "b1"}, {"id": "b2"}], "decisions": None}}

    out = jq.compile(value).input_value({"metadata": {}, "items": [decided, failed]}).first()["items"]

    assert out[0] == decided
    assert [(d["id"], d["action"]) for d in out[1]["metadata"]["decisions"]] == [("b1", "flag"), ("b2", "flag")]
    assert out[1]["metadata"]["degraded"] is True


def _flag_colour_use(blocks, decisions):
    transform = _step("Flag a block that uses a colour")["config"]["value"]
    doc = {"items": [{"metadata": {"decisions": decisions, "remediation": {"blocks": blocks}}}]}
    return jq.compile(transform).input_value(doc).first()["items"][0]["metadata"]["remediation"]["blocks"]


def _decision(block_id, colour_use="none", colour_hint=""):
    return {"id": block_id, "action": "keep", "reason": "", "label_of": "", "colour_use": colour_use, "colour_hint": colour_hint}


def test_a_block_that_uses_a_colour_as_a_pointer_is_flagged_with_the_suggested_wording():
    blocks = _flag_colour_use([_block("b1", "Look at the red line."), _block("b2", "Second.")], [_decision("b1", "pointer", "the line labelled A"), _decision("b2")])

    assert blocks[0]["flags"] == [{"code": "colour_use", "step": "colour", "reason": "colour used as a pointer; suggested wording: the line labelled A"}]
    assert blocks[1]["flags"] == []


def test_a_colour_pointer_without_a_hint_is_flagged_without_a_suggestion():
    (block,) = _flag_colour_use([_block("b1", "Look at the red line.")], [_decision("b1", "key")])

    assert block["flags"][0]["reason"] == "colour used as a key"


@pytest.mark.parametrize("colour_use", ["none", "observation"])
def test_a_colour_that_is_the_observation_is_not_flagged(colour_use):
    (block,) = _flag_colour_use([_block("b1", "The litmus turns red.")], [_decision("b1", colour_use)])

    assert block["flags"] == []


def test_a_figure_is_not_flagged_for_colour():
    (block,) = _flag_colour_use([{**_block("b1"), "type": "figure"}], [_decision("b1", "pointer", "x")])

    assert block["flags"] == []


def _alt_text_flags(accessibility):
    transform = _step("Turn the alt text check")["config"]["value"]
    doc = {"items": [{"metadata": {"kind": "image", "accessibility": accessibility}}]}
    return jq.compile(transform).input_value(doc).first()["items"][0]["metadata"]["accessibility"]["flags"]


def test_an_alt_text_the_model_could_not_read_becomes_a_flag():
    flags = _alt_text_flags({"alt_text": "", "review_needed": True, "review_reason": "part of it is unreadable"})

    assert flags == [{"code": "alt_text", "step": "alt_text", "reason": "part of it is unreadable"}]


def test_an_alt_text_the_model_accepted_has_no_flags():
    assert _alt_text_flags({"alt_text": "A line.", "review_needed": False, "review_reason": ""}) == []


def test_an_accessibility_result_that_already_has_flags_is_left_alone():
    existing = [{"code": "qr_unreadable", "step": "decode_codes", "reason": "QR code could not be read"}]

    assert _alt_text_flags({"alt_text": "", "flags": existing}) == existing


@pytest.mark.parametrize(
    ("source", "found", "flagged"),
    [
        ("The hat is here.", "he", False),
        ("concatenate", "cat", False),
        ("परकारों से", "परकार", False),
        ("he said", "he", True),
        ("(cat).", "cat", True),
        ("एक परकार लो।", "परकार", True),
    ],
)
def test_a_suggestion_matches_whole_words_only(source, found, flagged):
    block = _flag_suggestions([_block("b1", source), _block("b2", "Zed Zed")], [_proposal(found, "Zed")])[0]

    assert bool(block["flags"]) is flagged


@pytest.mark.parametrize(
    ("grade", "kept"),
    [("", ""), ("कक्षा 6", "कक्षा 6"), ("Class VI", "Class VI"), ("कक्षा 7", ""), ("7", "")],
)
def test_a_grade_is_kept_only_when_the_pages_print_it_with_its_class_word(grade, kept):
    transform = _step("Clear a grade")["config"]["value"]
    pages = [{"text": "अध्याय 7\nविज्ञान, कक्षा 6", "metadata": {}}, {"text": "Science, CLASS VI", "metadata": {}}]

    out = jq.compile(transform).input_value({"metadata": {"book": {"grade": grade}}, "items": pages}).first()

    assert out["metadata"]["book"]["grade"] == kept


def test_the_title_is_the_highest_heading_of_page_1_even_after_a_smaller_one():
    transform = _step("Keep one top heading")["config"]["value"]
    blocks = [{"id": "b1", "type": "heading", "level": 2}, {"id": "b2", "type": "heading", "level": 1}]
    doc = {"items": [{"metadata": {"page": 1, "blocks": blocks, "decisions": []}}]}

    out = jq.compile(transform).input_value(doc).first()["items"][0]["metadata"]["blocks"]

    assert [b["level"] for b in out] == [2, 1]


def test_a_suggested_word_seen_only_inside_other_words_is_not_evidence():
    block = _flag_suggestions([_block("b1", "the hat"), _block("b2", "Zedd Zedd")], [_proposal("hat", "Zed")])[0]

    assert block["flags"] == []


@pytest.mark.parametrize(
    ("source", "rows"),
    [
        (r"$$\begin{aligned} P &= AB \\ &= 2 \end{aligned}$$", ["P=AB", " =2"]),
        (r"$$\begin{gathered} = 5 \\[4pt] = 6 \end{gathered}$$", [" =5", " =6"]),
        (r"so $= 2$.", [" =2"]),
        (r"$A \& B$ and `$= 5$`", ["A&B"]),
    ],
)
def test_word_equations_keep_no_alignment_marks_and_no_bare_leading_equals(tmp_path, source, rows):
    from docx import Document

    from app.remediation import render

    out = tmp_path / "out.docx"
    render.markdown_to_format(source, "docx", out)
    render.fix_word_equations(out)

    body = Document(str(out)).element.body
    found = body.xpath(".//m:eqArr/m:e | .//m:mr/m:e") or body.xpath(".//m:oMath")

    assert ["".join(row.itertext()) for row in found] == rows
