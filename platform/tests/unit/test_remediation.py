from __future__ import annotations

import json
import re
from pathlib import Path
from types import SimpleNamespace

import jq
import pytest
import yaml
from docx import Document

pytest.importorskip("omni_ingest")

from app.remediation.detect_language import detect_language, resolve_language  # noqa: E402

TransformAgent = pytest.importorskip("omni_ingest.agent.enrichment").TransformAgent
model = pytest.importorskip("omni_ingest.core.model")


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        ("mar", ("mr", "Marathi")),
        ("brx", ("brx", "Bodo (India)")),
        ("sat", ("sat", "Santali")),
        ("or", ("or", "Odia")),
        ("Odia", ("or", "Odia")),
        ("Punjabi", ("pa", "Punjabi")),
        ("xx?", None),
        ("", None),
    ],
)
def test_resolve_language(value, expected):
    assert resolve_language(value) == expected


def test_marathi_text_is_not_hindi():
    assert detect_language("मुलांनी शाळेत जाण्यापूर्वी आपली पुस्तके व्यवस्थित ठेवली आहेत आणि ते आता खेळायला जात आहेत.") == "mr"


def test_english_text_with_a_few_kannada_letters_is_english():
    assert detect_language("All living organisms require food to grow. " * 5 + "ಕರ್ನಾಟಕ ಸರ್ಕಾರ ಇಲಾಖೆ") == "en"


def test_the_language_is_read_from_the_whole_text():
    assert detect_language("Reprint of the textbook\n" * 100 + "यह पाठ कक्षा के सभी विद्यार्थियों के लिए लिखा गया है।\n" * 2000) == "hi"


from app.remediation.render import markdown_to_format, render_remediation  # noqa: E402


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
                    "bbox": [0, 0, 64, 64],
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
                    "bbox": [0, 0, 64, 64],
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

    await translate_mod.run_translation("job-1", md, "kn", "Punjabi", _StubBlob())
    assert captured_params["params"]["source_language"] == "pa"

    await translate_mod.run_translation("job-1", md, "kn", "auto", _StubBlob())
    params = captured_params["params"]
    assert params["source_language"] == "auto"

    with pytest.raises(ValueError, match="not supported for translation"):
        await translate_mod.run_translation("job-1", md, "kn", "xx?", _StubBlob())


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
        "transform",
        "extract",
        "transform",
        "clean_figures",
        "extract",
        "transform",
        "parse_page",
        "place_by_layout",
        "extract",
        "transform",
        "extract",
        "transform",
        "extract",
        "transform",
        "build_page",
        "transform",
        "transform",
        "extract",
        "transform",
        "decode_codes",
        "extract",
        "transform",
        "extract",
        "transform",
        "aggregate_review_feedback",
        "transform",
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


def _pipeline_steps():
    return yaml.safe_load((Path(__file__).parents[2] / "app" / "remediation" / "textbook_remediation.yaml").read_text())["steps"]


def _step(description_prefix):
    return next(s for s in _pipeline_steps() if s.get("description", "").startswith(description_prefix))


def _decide_assertions():
    return _step("Read the structure of every page")["config"]["assertions"]


def _decide_assertion():
    return _decide_assertions()[0]["expr"]


def test_decide_prompt_keeps_a_chapter_word_that_is_its_own_block():
    prompt = _step("Read the structure of every page")["config"]["prompt"]

    assert "when they are blocks of their own, printed small" in " ".join(prompt.split())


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
    output = [{"id": i, "action": drops.get(i, "keep"), "reason": "", "continues": "", "colour_use": "none", "colour_words": []} for i in ("b1", "b2", "b3")]
    assert jq.compile(_decide_assertion(), args={"item": _PAGE_BLOCKS}).input_value({"corrections": [], "blocks": output}).first() is valid


@pytest.mark.parametrize(
    ("text", "use", "words", "valid"),
    [
        ("看红色三角形", "pointer", ["红色"], True),
        ("one hundred", "pointer", ["red"], False),
        ("Look at the Red line.", "pointer", ["red"], True),
        ("Look at the line.", "pointer", [], False),
        ("Look at the line.", "none", [], True),
    ],
)
def test_a_colour_word_is_found_in_text_without_spaces(text, use, words, valid):
    item = {"metadata": {"blocks": [{"id": "b1", "type": "paragraph", "text": text, "items": [], "header": [], "rows": []}]}}

    assert jq.compile(_decide_assertions()[1]["expr"], args={"item": item}).input_value({"corrections": [], "blocks": [_decision("b1", use, words)]}).first() is valid


@pytest.mark.parametrize(
    ("text", "kept", "codes"),
    [
        ("a.  f.  " + "g.  " * 30 + "g.", "a.  f.  g.", ["ocr_repeat"]),
        ("(ख)\n" * 5 + "x", "(ख)\nx", ["ocr_repeat"]),
        ("1 1 1 1 1 1", "1 1 1 1 1 1", []),
        ("g. g. g. g.", "g. g. g. g.", []),
    ],
)
def test_a_label_the_ocr_repeats_is_written_once_and_flagged(text, kept, codes):
    page = {"id": "p1", "metadata": {"layout": [{"type": "list", "text": text, "flags": []}]}}

    (block,) = _transform("Rebuild page items", {"items": [page, {"id": "f1", "metadata": {"kind": "image"}}]})["items"][0]["metadata"]["layout"]

    assert (block["text"], [flag["code"] for flag in block["flags"]]) == (kept, codes)


@pytest.mark.parametrize(
    ("tops", "dropped", "actions"),
    [
        ([10, 12, 10], [0, 1], ["drop", "drop", "drop"]),
        ([10, 12, 10], [], ["keep", "keep", "keep"]),
        ([10, 12], [0], ["drop", "keep"]),
        ([10, 12, 10, 300], [0, 1], ["drop", "drop", "drop", "keep"]),
    ],
)
def test_a_running_header_is_dropped_on_every_page(tops, dropped, actions):
    pages = [
        {"id": f"p{n}", "metadata": {"page": n + 2, "blocks": [_layout_block("b1", "paragraph", [0, top, 99, top + 10], text=f"Book {'|।'[n % 2]} 6")], "decisions": [{"id": "b1", "action": "drop" if n in dropped else "keep", "reason": "", "label_of": ""}]}}
        for n, top in enumerate(tops)
    ]

    out = _applied(pages)

    assert [page["metadata"]["decisions"][0]["action"] for page in out] == actions
    assert all(page["metadata"]["decisions"][0]["reason"] for n, page in enumerate(out) if actions[n] == "drop" and n not in dropped)


def test_a_repeated_heading_that_is_dropped_on_one_page_stays_on_the_others():
    pages = [
        {"id": f"p{n}", "metadata": {"page": n + 2, "blocks": [_layout_block("b1", "heading", [0, 10, 99, 20], text="Summary")], "decisions": [{"id": "b1", "action": action, "reason": "", "label_of": ""}]}}
        for n, action in enumerate(["keep", "drop", "keep", "keep"])
    ]

    assert [page["metadata"]["decisions"][0]["action"] for page in _applied(pages)] == ["keep", "drop", "keep", "keep"]


def _text_block(kind, text="", items=(), markers=(), **fields):
    return {**_layout_block("b1", kind, [0, 0, 9, 9], role="text", text=text, flags=[]), "items": list(items), "markers": list(markers), "depths": [0] * len(items), "header": [], "rows": [], **fields}


def _relabelled(block, read):
    return _transform("Give every list item its printed label", {"items": [{"metadata": {"blocks": [block], "list_items": [{"id": i, "items": [{"label": a, "start": b} for a, b in items]} for i, items in read.items()]}}]})["items"][0]["metadata"]["blocks"]


@pytest.mark.parametrize(
    ("marker", "text", "read", "markers", "items", "codes"),
    [
        ("1.", "Find it.", [("a.", "Find it")], ["a."], ["Find it."], ["list_labels"]),
        ("1.", "8. ताप मापिए।", [("8.", "ताप")], ["8."], ["ताप मापिए।"], ["list_labels"]),
        ("1.", "a. Find it.", [("1.", "a. Find")], ["1."], ["a. Find it."], []),
        ("•", "Find it.", [("", "Find")], [""], ["Find it."], []),
        ("3.", "Fill the gap. 3.1 One fuel is ...", [("3.", "Fill"), ("3.1", "One fuel")], ["3.", "3.1"], ["Fill the gap.", "One fuel is ..."], []),
        ("(ग)", "ताजे फल पोषण", [("(ग)", "ताजे"), ("", "पोषण")], ["(ग)", ""], ["ताजे फल", "पोषण"], []),
        ("1.", "5 + 3 = ? $\\diamond$ Next", [("1.", "5 + 3"), ("", "Next")], ["1.", ""], ["5 + 3 = ?", "Next"], []),
        ("2.", "Words before the start", [("2.", "the start")], ["2."], ["Words before the start"], []),
        ("2.", "Words ◆ the start", [("2.", "the start")], ["2."], ["Words ◆ the start"], []),
        ("3.", "Fill the gap. 3.1 One fuel is", [("3.1", "One fuel")], ["3.", "3.1"], ["Fill the gap.", "One fuel is"], []),
    ],
)
def test_a_list_item_gets_its_printed_label_and_run_in_items_are_cut(marker, text, read, markers, items, codes):
    (block,) = _relabelled(_text_block("list", items=[text], markers=[marker]), {"b1.0": read})

    assert (block["markers"], block["items"], [flag["code"] for flag in block["flags"]]) == (markers, items, [*dict.fromkeys(codes)])


def test_a_paragraph_whose_lines_have_printed_bullets_becomes_a_list_after_its_stem():
    stem, items = _relabelled(_text_block("paragraph", "Key Points\n$\\diamond$ One thing.\n$\\diamond$ Two things."), {"b1": [("", "One thing"), ("", "Two things")]})

    assert (stem["id"], stem["type"], stem["text"]) == ("b1", "paragraph", "Key Points")
    assert (items["id"], items["type"], items["text"], items["items"], items["markers"], items["depths"]) == ("b1-list", "list", "", ["One thing.", "Two things."], ["•", "•"], [0, 0])


def test_a_short_word_in_front_of_a_printed_label_is_kept():
    stem, items = _relabelled(_text_block("paragraph", "Ans. a. Size of it."), {"b1": [("a.", "Size")]})

    assert (stem["text"], items["markers"], items["items"]) == ("Ans.", ["a."], ["Size of it."])


@pytest.mark.parametrize(("text", "read"), [("One.\nTwo.", []), ("a.", [("a.", "a.")]), ("C.", [("c.", "C.")]), ("Ans. a.", [("a.", "Ans.")])])
def test_a_paragraph_that_holds_no_item_or_only_a_label_is_unchanged(text, read):
    block = _text_block("paragraph", text)

    assert _relabelled(block, {"b1": read}) == [block]


def _labels_are_accepted(label, start, text="8. Find it now"):
    (block,) = _relabelled(_text_block("list", items=[text], markers=["1."]), {"b1.0": [(label, start)]})
    return "labels_unread" not in [flag["code"] for flag in block["flags"]]


@pytest.mark.parametrize(
    ("label", "start", "accepted"),
    [("8.", "Find it", True), ("(ii)", "Find", True), ("3.1", "Find", True), ("(घ)", "Find", True), ("", "Find", True), ("8. Find", "it", False), ("चरण 1—", "Find", True)],
)
def test_a_label_is_short(label, start, accepted):
    assert _labels_are_accepted(label, start) is accepted


def test_one_bad_label_costs_only_its_own_block():
    blocks = [{**_text_block("list", items=["Find it", "Look"], markers=["1.", "2."]), "id": block_id} for block_id in ("b1", "b2")]
    read = [{"id": f"{block_id}.{n}", "items": [{"label": label, "start": ""}]} for block_id, n, label in [("b1", 0, "a."), ("b1", 1, "b. is a long label"), ("b2", 0, "c."), ("b2", 1, "d.")]]

    (page,) = _transform("Give every list item", {"items": [{"metadata": {"blocks": blocks, "list_items": read}}]})["items"]

    assert [block["markers"] for block in page["metadata"]["blocks"]] == [["a.", "2."], ["c.", "d."]]
    assert ["labels_unread" in [flag["code"] for flag in block["flags"]] for block in page["metadata"]["blocks"]] == [True, False]


def test_an_inner_item_that_is_not_in_the_text_is_flagged_and_changes_nothing():
    (block,) = _relabelled(_text_block("list", items=["Find it now"], markers=["1."]), {"b1.0": [("1.", "Find it"), ("2.", "Look")]})

    assert (block["markers"], block["items"], [flag["code"] for flag in block["flags"]]) == (["1."], ["Find it now"], ["list_labels"])


@pytest.mark.parametrize("start", ["1/2 of", ""])
def test_a_label_is_used_also_when_the_start_was_copied_wrongly(start):
    (block,) = _relabelled(_text_block("list", items=[r"8. $\frac{1}{2}$ of it"], markers=["1."]), {"b1.0": [("8.", start)]})

    assert (block["markers"], block["items"]) == (["8."], [r"$\frac{1}{2}$ of it"])


@pytest.mark.parametrize(("key", "code"), [("list_items", "labels_unread"), ("colour_marks", "cells_unread")])
def test_a_page_whose_labels_or_cells_could_not_be_read_gets_a_page_flag(key, code):
    out = _transform("Flag what the output lacks", {"items": [{"metadata": {key: None}}]})["items"][0]

    assert [flag["code"] for flag in out["metadata"]["page_flags"]] == [code]


@pytest.mark.parametrize(("count", "text", "codes"), [(1000, "x", ["ocr_repeat"]), (20, None, None)])
def test_a_long_run_of_labels_with_no_text_is_removed_and_the_page_flagged(count, text, codes):
    run = "x " + " ".join(f"{n}." for n in range(1, count + 1))

    out = _transform("Rebuild page items", {"items": [{"metadata": {"layout": [{"type": "list", "text": run, "flags": []}]}}]})["items"][0]["metadata"]

    assert out["layout"][0]["text"].strip() == (text or run)
    assert (codes and [flag["code"] for flag in out["page_flags"]]) == codes


def test_math_whose_commands_the_ocr_spelled_out_is_written_as_math():
    text = r"$\backslash frac\{1\}\{2\}$ and $\backslash sqrt\{4\}$ and $\{1, 2\}$"

    out = _transform("Rebuild page items", {"items": [{"metadata": {"layout": [{"type": "table", "text": text, "flags": []}]}}]})["items"][0]["metadata"]

    assert out["layout"][0]["text"] == r"$\frac{1}{2}$ and $\sqrt{4}$ and $\{1, 2\}$"


def test_a_picture_added_from_the_pdf_is_not_dropped_for_its_words():
    items = [{"metadata": {"recovered": True, "figure_kind": {"kind": kind}}} for kind in ("picture", "text_only")]

    assert ["recovered" in item["metadata"] for item in _transform("Keep a picture that was added", {"items": items})["items"]] == [False, True]


def _with_corrections(blocks, corrections, decisions=()):
    blocks = [{"header": [], "rows": [], **block} for block in blocks]
    decisions = list(decisions) or [_decision(block["id"], label_of="") for block in blocks]
    page = {"metadata": {"corrections": corrections, "decisions": decisions, "remediation": {"blocks": blocks}}}
    return _transform("Note the colour words", {"items": [page]})["items"][0]["metadata"]["remediation"]["blocks"]


def _corrected(blocks, *corrections, **fields):
    return _with_corrections(blocks, [{**correction, "agreed": True} for correction in corrections], **fields)[0]


@pytest.mark.parametrize(
    ("text", "result", "code"),
    [
        ("यह प्रकार की सहायता से", "यह परकार की सहायता से", "ocr_corrected"),
        ("इस प्रकार प्रकार की सहायता से", "इस प्रकार प्रकार की सहायता से", "ocr_suggestion"),
        ("प्रकारों की सहायता से", "प्रकारों की सहायता से", "ocr_suggestion"),
    ],
)
def test_a_correction_is_used_only_when_its_place_is_certain_and_else_flagged(text, result, code):
    block = _corrected([_block("b1", text)], _proposal("प्रकार", "परकार"))

    assert (block["text"], [flag["code"] for flag in block["flags"]]) == (result, [code])


@pytest.mark.parametrize(("printed", "agreed"), [("परकार", True), ("", False), ("प्रकार", False)])
def test_a_correction_needs_the_second_reading(printed, agreed):
    page = {"id": "p1", "metadata": {"page": 2, "proposals": [{"id": 0, "printed": printed}], "decisions": {"corrections": [_proposal("प्रकार", "परकार")], "blocks": []}, "blocks": []}}

    (out,) = _transform("Apply the structure", {"items": [page]})["items"]

    assert [correction["agreed"] for correction in out["metadata"]["corrections"]] == [agreed]


def test_a_correction_to_a_word_the_book_never_prints_is_only_suggested():
    parts = ["विज्ञान मेला।", "विज्ञान पढ़िए।", "विज्ञान की पुस्तक।"]
    out = _corrected([_block(f"b{n}", part) for n, part in enumerate(parts, 1)], _proposal("विज्ञान", "बिज्ञान"))

    assert (out["text"], [flag["code"] for flag in out["flags"]]) == (parts[0], ["ocr_suggestion"])


def test_a_correction_in_a_table_keeps_empty_cells():
    block = _corrected([{**_block("b1"), "header": ["प्रकार"], "rows": [["", "अ"]]}], _proposal("प्रकार", "परकार"))

    assert (block["text"], block["header"], block["rows"]) == ("", ["परकार"], [["", "अ"]])


@pytest.mark.parametrize(("found", "replacement", "codes"), [("☼ ☼", "☺ ☺", ["ocr_suggestion"]), ("☼ ☼", "☼ ☼.", []), ("☼ ☼", "☼☼", ["ocr_corrected"])])
def test_an_agreed_symbol_correction_is_flagged_not_dropped(found, replacement, codes):
    block = _corrected([_block("b1", "क ☼ ☼ ख")], _proposal(found, replacement))

    assert [flag["code"] for flag in block["flags"]] == codes
    assert codes == ["ocr_corrected"] or block["text"] == "क ☼ ☼ ख"


def test_a_correction_reaches_a_caption_joined_to_its_figure():
    figure = {**_block("b1", "चित्र 1 कंगास"), "type": "figure"}
    decisions = [_decision("b1", label_of=""), _decision("b2", label_of="b1")]

    block = _corrected([figure], _proposal("कंगास", "कंपास", block_id="b2"), decisions=decisions)

    assert (block["text"], [flag["code"] for flag in block["flags"]]) == ("चित्र 1 कंपास", ["ocr_corrected"])


def test_the_second_reader_is_not_told_which_reading_is_the_ocr():
    page = {"metadata": {"blocks": [_text_block("paragraph", "यह प्रकार की")], "decisions": {"corrections": [_proposal("प्रकार", "परकार")]}}}
    (item,) = jq.compile(_step("Read the page again")["config"]["foreach"]).input_value({"items": [page]}).all()

    assert item["doubts"] == [{"id": 0, "readings": sorted(["परकार", "प्रकार"]), "text": "यह ___ की"}]


def _compared(text, missing, flags=()):
    page = {"metadata": {"page_flags": list(flags), "missing": missing, "remediation": {"blocks": [_text_block("paragraph", text)], "removed_artifacts": []}}}
    return [(flag["code"], flag["reason"]) for flag in _transform("Flag what the output lacks", {"items": [page]})["items"][0]["metadata"].get("page_flags", [])]


_PDF_FLAG = {"code": "text_missing", "step": "recover_figures", "reason": "x"}


def test_print_that_the_output_lacks_is_flagged_with_its_words():
    ((code, reason),) = _compared("Find the angles.", [{"kind": "text", "printed": "∠U = 35°", "place": "lower left triangle"}])

    assert code == "text_missing" and "∠U = 35°" in reason and "lower left triangle" in reason


def test_a_short_missing_text_is_flagged_as_not_looked_up():
    ((code, reason),) = _compared("Page 12 of the lesson", [{"kind": "text", "printed": "12", "place": ""}])

    assert (code, reason) == ("text_missing", "this printed text may be missing, it is too short to look up in the output: 12")


def test_print_that_the_output_holds_is_not_flagged_and_an_unconfirmed_pdf_flag_goes():
    assert _compared(r"$\angle U = 35^\circ$ here", [{"kind": "text", "printed": "∠U = 35°", "place": ""}], [_PDF_FLAG]) == []


@pytest.mark.parametrize(("prints_picture", "codes"), [(True, ["picture_missing"]), (False, [])])
def test_a_picture_is_not_missing_on_a_page_that_prints_none(prints_picture, codes):
    page = {"metadata": {"prints_picture": prints_picture, "missing": [{"kind": "picture", "printed": "", "place": "top"}], "remediation": {"blocks": [], "removed_artifacts": []}}}

    (out,) = _transform("Flag what the output lacks", {"items": [page]})["items"]

    assert _codes(out["metadata"], "page_flags") == codes


def test_a_page_that_could_not_be_compared_keeps_the_pdf_flag():
    assert [code for code, _ in _compared("x", None, [_PDF_FLAG])] == ["text_missing", "not_compared"]


def test_the_final_check_changes_no_block():
    blocks = [_text_block("paragraph", "Seven dots"), _text_block("table", rows=[["a", "▲ ▲"]])]
    missing = [{"kind": kind, "printed": "8 dots", "place": "top"} for kind in ("text", "picture", "count")]
    page = {"metadata": {"missing": missing, "remediation": {"blocks": blocks, "removed_artifacts": []}}}

    (out,) = _transform("Flag what the output lacks", {"items": [page]})["items"]

    assert out["metadata"]["remediation"]["blocks"] == blocks
    assert [flag["code"] for flag in out["metadata"]["page_flags"]] == ["text_missing", "picture_missing", "count_differs"]


def test_the_book_profile_has_a_fallback():
    config = _step("Build the book profile")["config"]

    assert jq.compile(config["on_error"]).input_value({}).first() == dict.fromkeys(config["schema"]["required"], "")


def test_every_model_step_goes_on_when_the_model_does_not_answer():
    steps = [step["config"] for step in _pipeline_steps() if step["agent"] == "extract"]

    assert steps and all(config["timeout"] == 60 and config["on_error"] for config in steps)


def _transform(description_prefix, document):
    return jq.compile(_step(description_prefix)["config"]["value"]).input_value(document).first()


def _applied(items):
    for item in items:
        if "decisions" in item["metadata"]:
            item["metadata"] = {"page": 2, **item["metadata"], "decisions": {"corrections": [], "blocks": item["metadata"]["decisions"]}}
    return _transform("Apply the structure", {"items": items})["items"]


def _layout_block(block_id, kind, bbox, **fields):
    return {"id": block_id, "type": kind, "bbox": bbox, "text": "", "image_id": "", "label_of": "", "table_of": "", **fields}


def test_a_part_label_goes_to_the_picture_beside_it():
    blocks = [
        _layout_block("b1", "figure", [0, 0, 300, 120], image_id="f1"),
        _layout_block("b2", "paragraph", [305, 100, 320, 112], text="(क)"),
        _layout_block("b3", "paragraph", [305, 230, 320, 242], text="(ख)"),
        _layout_block("b4", "figure", [0, 125, 300, 245], image_id="f2"),
        _layout_block("b5", "paragraph", [305, 200, 320, 212], text="अलग बात"),
        _layout_block("b6", "paragraph", [0, 125, 20, 137], text="(ग)"),
    ]

    (page,) = _applied([{"id": "p1", "metadata": {"blocks": blocks, "decisions": [_decision(block["id"]) for block in blocks]}}])

    assert [block["id"] for block in page["metadata"]["blocks"]] == ["b2", "b1", "b3", "b4", "b5", "b6"]


def test_a_part_label_goes_above_the_picture_under_it():
    blocks = [
        _layout_block("b1", "paragraph", [80, 100, 95, 112], text="(क)"),
        _layout_block("b2", "paragraph", [280, 100, 295, 112], text="(ख)"),
        _layout_block("b3", "figure", [250, 120, 320, 200], image_id="f2"),
        _layout_block("b4", "figure", [50, 120, 120, 200], image_id="f1"),
        _layout_block("b5", "figure", [50, 400, 120, 500], image_id="f3"),
    ]

    (page,) = _applied([{"id": "p1", "metadata": {"blocks": blocks, "decisions": [_decision(block["id"]) for block in blocks]}}])

    assert [block["id"] for block in page["metadata"]["blocks"]] == ["b1", "b4", "b2", "b3", "b5"]


def test_the_label_of_a_figure_comes_from_the_layout():
    blocks = [
        _layout_block("b1", "figure", [0, 200, 99, 300], image_id="f1"),
        _layout_block("b2", "paragraph", [0, 305, 99, 315], label_of="b1"),
        _layout_block("b3", "paragraph", [0, 400, 99, 410], label_of="b4"),
        _layout_block("b4", "table", [0, 420, 99, 500]),
        _layout_block("b5", "list", [0, 520, 99, 540], label_of="b1"),
    ]
    decisions = [{"id": block["id"], "action": "keep"} for block in blocks]

    out = _applied([{"id": "p1", "metadata": {"blocks": blocks, "decisions": decisions}}])

    assert [d["label_of"] for d in out[0]["metadata"]["decisions"]] == ["", "b1", "", "", ""]


def test_the_link_text_is_the_printed_caption():
    blocks = [
        _layout_block("b1", "heading", [0, 0, 100, 20]),
        _layout_block("b2", "figure", [400, 50, 460, 110], image_id="q"),
        _layout_block("b3", "paragraph", [400, 112, 460, 122], role="footer"),
        _layout_block("b4", "paragraph", [0, 112, 100, 122]),
    ]
    decisions = [{"id": "b1", "action": "keep"}, {"id": "b2", "action": "keep"}, {"id": "b3", "action": "drop"}, {"id": "b4", "action": "drop"}]
    items = [{"id": "q", "metadata": {"figure_kind": {"kind": "code"}}}, {"id": "p1", "metadata": {"blocks": blocks, "decisions": decisions}}]

    out = _applied(items)

    assert [(d["label_of"], d["action"]) for d in out[1]["metadata"]["decisions"]] == [("", "keep"), ("", "keep"), ("b2", "keep"), ("", "drop")]


@pytest.mark.parametrize(("bottom", "action", "expected"), [(122, "flag", ("b1", "flag")), (160, "drop", ("", "drop"))])
def test_a_body_paragraph_is_not_the_caption_of_a_code(bottom, action, expected):
    blocks = [_layout_block("b1", "figure", [400, 50, 460, 110], image_id="q"), _layout_block("b2", "paragraph", [400, 112, 460, bottom])]
    items = [{"id": "q", "metadata": {"figure_kind": {"kind": "code"}}}, {"id": "p1", "metadata": {"blocks": blocks, "decisions": [{"id": "b1", "action": "keep"}, {"id": "b2", "action": action}]}}]

    decision = _applied(items)[1]["metadata"]["decisions"][1]

    assert (decision["label_of"], decision["action"]) == expected


def _linked(blocks):
    page = {"metadata": {"blocks": [{"id": "b3", "type": "figure"}, {"id": "b5", "type": "figure"}], "remediation": {"blocks": blocks}}}
    return [(b["id"], b["text"]) for b in _transform("Put the link of a code", {"items": [page]})["items"][0]["metadata"]["remediation"]["blocks"]]


_LINK = {"id": "b3", "type": "paragraph", "text": "[0675CH01](https://example.org/?id=0675CH01)"}


@pytest.mark.parametrize(("first", "order"), [("heading", ["b1", "b3", "b2", "b4"]), ("paragraph", ["b3", "b1", "b2", "b4"])])
def test_the_link_goes_after_the_heading_above_the_code(first, order):
    blocks = [{"id": "b1", "type": first, "text": "a"}, {"id": "b2", "type": "paragraph", "text": "b"}, _LINK, {"id": "b4", "type": "heading", "text": "c"}]

    assert [block_id for block_id, _ in _linked(blocks)] == order


@pytest.mark.parametrize(("printed", "text", "codes"), [("06/5CH01", "0675CH01", []), ("0675CH01", "0675CH01", []), ("Scan me", "Scan me", ["link_caption"])])
def test_a_link_text_takes_the_spelling_of_the_address_or_is_flagged(printed, text, codes):
    link = {**_LINK, "text": f"[{printed}](https://example.org/?id=0675CH01)"}
    page = {"metadata": {"blocks": [{"id": "b3", "type": "figure"}], "remediation": {"blocks": [link]}}}

    (block,) = _transform("Put the link of a code", {"items": [page]})["items"][0]["metadata"]["remediation"]["blocks"]

    assert block["text"] == f"[{text}](https://example.org/?id=0675CH01)"
    assert [flag["code"] for flag in block.get("flags", [])] == codes


@pytest.mark.parametrize(
    ("caption", "again", "text"),
    [("SCANNER", "0675CH01", "0675CH01"), ("https://example.org/?id=0675CH01", "0675CH01", "0675CH01"), ("Scan me", "Scan me", "Scan me"), ("Scan me", "0675CH07", "Scan me")],
)
def test_a_code_caption_is_read_again_and_used_when_the_address_has_it(caption, again, text):
    link = {**_LINK, "text": f"[{caption}](https://example.org/?id=0675CH01)"}
    page = {"id": "p1", "metadata": {"blocks": [{"id": "b3", "type": "figure"}], "remediation": {"blocks": [link]}, "code_text": {"printed": again}}}

    assert len(jq.compile(_step("Read the text printed at a code")["config"]["foreach"]).input_value({"items": [page, {"id": "f1", "metadata": {}}]}).all()) == 1
    (block,) = _transform("Put the link of a code", {"items": [page]})["items"][0]["metadata"]["remediation"]["blocks"]
    assert block["text"] == f"[{text}](https://example.org/?id=0675CH01)"
    assert [flag["code"] for flag in block["flags"]] == ["link_caption"]


def test_two_links_under_one_heading_keep_their_order():
    blocks = [{"id": "b1", "type": "heading", "text": "a"}, {"id": "b2", "type": "paragraph", "text": "b"}, _LINK, {**_LINK, "id": "b5"}]

    assert [block_id for block_id, _ in _linked(blocks)] == ["b1", "b3", "b5", "b2"]


def _joined(blocks, continues):
    decisions = [{"id": block["id"], "continues": continues.get(block["id"], "")} for block in reversed(blocks)]
    page = {"metadata": {"decisions": decisions, "remediation": {"blocks": blocks}}}
    out = _transform("Join a paragraph", {"items": [page]})["items"][0]["metadata"]["remediation"]["blocks"]
    return [(block["id"], block["text"], [flag["code"] for flag in block["flags"]]) for block in out]


def _part(block_id, text, kind="paragraph", *codes):
    return {"id": block_id, "type": kind, "text": text, "flags": [{"code": code, "step": "s", "reason": "r"} for code in codes]}


def test_a_continued_paragraph_joins_the_earlier_one():
    blocks = [_part("b1", "the one", "paragraph", "x"), _part("b2", "", "figure"), _part("b3", "two", "paragraph", "y"), _part("b4", "three")]

    assert _joined(blocks, {"b3": "b1", "b4": "b3"}) == [("b1", "the one two three", ["x", "y"]), ("b2", "", [])]


def test_a_join_adds_no_space_to_text_that_has_none():
    assert _joined([_part("b1", "看红色"), _part("b2", "三角形")], {"b2": "b1"}) == [("b1", "看红色三角形", [])]


@pytest.mark.parametrize("target", ["b2", "b4", "b9"])
def test_continues_that_is_not_an_earlier_paragraph_is_ignored_and_flagged(target):
    blocks = [_part("b1", "one"), _part("b2", "", "figure"), _part("b3", "two"), _part("b4", "three")]

    assert _joined(blocks, {"b3": target}) == [("b1", "one", []), ("b2", "", []), ("b3", "two", ["continues_ignored"]), ("b4", "three", [])]


def _joined_pages(*pages, **continues):
    items = [{"metadata": {"page": n, "decisions": [_decision(block["id"], continues=continues.get(f"p{n}_{block['id']}", "")) for block in blocks], "remediation": {"blocks": blocks}}} for n, blocks in enumerate(pages, 1)]
    out = _transform("Join a paragraph", {"items": items})["items"]
    return [[(block["id"], block["text"], [flag["code"] for flag in block["flags"]]) for block in page["metadata"]["remediation"]["blocks"]] for page in out], [page["metadata"].get("continued") for page in out]


def test_a_paragraph_continues_across_a_page():
    first = [_part("b1", "the one"), _part("b2", "two", "paragraph", "x"), _part("b3", "", "figure")]
    second = [_part("b1", "", "figure"), _part("b2", "three", "paragraph", "y"), _part("b3", "four")]

    pages, continued = _joined_pages(first, second, p1_b2="b1", p2_b2="previous_page.b2", p2_b3="b2")

    assert pages == [[("b1", "the one two three four", ["x", "y"]), ("b3", "", [])], [("b1", "", [])]]
    assert continued == [None, ["three", "four"]]


@pytest.mark.parametrize("target", ["previous_page.b9", "previous_page.b2"])
def test_a_page_that_continues_no_paragraph_is_flagged(target):
    pages, _ = _joined_pages([_part("b1", "one"), _part("b2", "", "figure")], [_part("b1", "two")], p2_b1=target)

    assert pages[1] == [("b1", "two", ["continues_ignored"])]


def test_the_first_page_continues_nothing():
    assert _joined_pages([_part("b1", "one")], p1_b1="previous_page.b1")[0] == [[("b1", "one", ["continues_ignored"])]]


def test_the_model_sees_the_last_texts_of_the_page_before():
    def block(block_id, role="text", text="x", **fields):
        return _layout_block(block_id, "paragraph", [0, 0, 9, 9], role=role, text=text, **fields)

    pages = [{"metadata": {"page": 1, "blocks": [block("b1"), block("b2"), block("b3", text="y" * 300), block("b4", "footer"), block("b5", label_of="b9")]}}, {"metadata": {"page": 2, "blocks": []}}]

    first, second = jq.compile(_step("Read the structure")["config"]["foreach"]).input_value({"metadata": {"book": {}}, "items": pages}).all()

    assert (first["before"], second["before"]) == ([], [{"id": "previous_page.b1", "text": "x"}, {"id": "previous_page.b2", "text": "x"}, {"id": "previous_page.b3", "text": "y" * 200}])


def test_a_page_the_ocr_cannot_read_does_not_stop_the_job():
    assert _step("Read page text")["config"]["keep_failed"] is True


def test_a_page_whose_ocr_failed_is_not_flagged_twice():
    pages = [{"id": "p1", "metadata": {"page_flags": [{"code": "ocr_failed"}], "ocr_error": "ReadTimeout: "}}]

    assert _transform("Flag what the output lacks", {"items": pages})["items"] == pages


@pytest.mark.parametrize(
    ("pages", "errors", "passes"),
    [(3, ["p0"] * 3, True), (10, ["p0", "p1", "p2"], False), (10, ["p0", "p1"], True), (1, ["p0"], True)],
)
def test_the_gate_counts_pages_and_figures_once(pages, errors, passes):
    expr = _step("Stop the job")["validation"][0]["expr"]
    items = [{"id": f"p{i}", "metadata": {"blocks": []}} for i in range(pages)]

    assert jq.compile(expr).input_value({"metadata": {"step_errors": [{"item": item} for item in errors]}, "items": items}).first() is passes


def test_the_gate_counts_a_page_whose_ocr_failed():
    expr = _step("Stop the job")["validation"][0]["expr"]
    items = [{"id": f"p{i}", "metadata": {"blocks": [], **({"ocr_error": "x"} if i < 3 else {})}} for i in range(10)]

    assert jq.compile(expr).input_value({"metadata": {"step_errors": [{"item": "p0"}]}, "items": items}).first() is False


_DESCRIBED = {"kind": "picture", "label": "", "sentences": [], "statements": [], "unreadable": False}


def _picture_page(*pictures, text="Look at the picture.", text_box=(0, 0, 90, 10)):
    layout = [{"type": "text", "bbox": list(text_box), "image_id": "", "text": text, "flags": []}]
    items = [{"id": "p1", "metadata": {"layout": layout}}]
    for n, (described, check) in enumerate(pictures, 1):
        layout.append({"type": "image", "bbox": [0, 100 * n, 90, 100 * n + 60], "image_id": f"f{n}", "text": "", "flags": []})
        items.append({"id": f"f{n}", "metadata": {"kind": "image", "figure_kind": {**_DESCRIBED, **described}, "accessibility": check}})
    return {"items": items}


def _picture_text(*pictures, **page):
    page, *figures = (item["metadata"] for item in _transform("Keep the statements about a picture", _picture_page(*pictures, **page))["items"])
    return page, [figure["accessibility"] for figure in figures]


def _check(*right, sentences=(), label="", colour=()):
    return {"statements": [{"id": n, "seen": "", "right": ok, "colour": n in colour} for n, ok in enumerate(right)], "sentences": list(sentences), "label": label}


def _codes(holder, key="flags"):
    return [flag["code"] for flag in holder.get(key, [])]


@pytest.mark.parametrize(
    ("check", "alt_text", "codes"),
    [
        (_check(True, True, True), "A. B. C.", []),
        (_check(True, False, True), "A. C.", ["alt_text_cut"]),
        (_check(True, True, True, colour=(1,)), "A. C.", ["alt_text_cut"]),
        (_check(True, True), "A. B.", ["alt_text_cut"]),
        (_check(False, False, False), "", ["alt_text_unsupported"]),
        (None, "", ["alt_text_unchecked"]),
    ],
    ids=["right", "wrong", "names a colour", "without an answer", "no right statement", "failed check"],
)
def test_only_a_statement_that_was_found_right_is_in_the_alt_text(check, alt_text, codes):
    _, (accessibility,) = _picture_text(({"statements": ["A.", "B.", "C."]}, check))

    assert (accessibility["alt_text"], _codes(accessibility)) == (alt_text, codes)


def test_a_statement_with_two_answers_needs_both_to_be_right():
    check = {"statements": [{"id": 0, "seen": "", "right": right, "colour": False} for right in (True, False)], "sentences": [], "label": ""}

    _, (accessibility,) = _picture_text(({"statements": ["A."]}, check))

    assert accessibility["alt_text"] == ""


def test_a_code_has_no_alt_text_flag_and_an_unreadable_picture_has_one():
    _, accessibilities = _picture_text(({"kind": "code"}, None), ({"statements": ["A."], "unreadable": True}, _check(True)))

    assert [_codes(accessibility) for accessibility in accessibilities] == [[], ["alt_text"]]


@pytest.mark.parametrize(
    ("again", "written", "reason"),
    [
        (["They run 5 rounds on the outer track"], True, "check its place"),
        (["Look!", "They run 5 rounds on the", "outer track."], True, "check its place"),
        (["They ran 5 rounds on the outer track."], True, "They run 5 rounds on the outer track. / They ran 5 rounds on the outer track."),
        (["They run 6 rounds on the outer track."], False, "They run 5 rounds on the outer track."),
        (["They walk 5 rounds in the outer track."], False, "They run 5 rounds on the outer track."),
        ([], False, "They run 5 rounds on the outer track."),
    ],
    ids=["same", "cut in other places", "one word differs", "a number differs", "two words differ", "not read again"],
)
def test_a_printed_sentence_is_written_only_when_two_readings_nearly_agree(again, written, reason):
    sentence = "They run 5 rounds on the outer track."

    page, _ = _picture_text(({"sentences": [sentence]}, _check(sentences=again)))

    assert [block["text"] for block in page["layout"]] == ["Look at the picture.", "", *([sentence] if written else [])]
    flag = page["layout"][-1]["flags"][0] if written else page["page_flags"][0]
    assert flag["code"] == ("written_from_figure" if written else "picture_text_unread")
    assert flag["reason"].endswith(reason)


@pytest.mark.parametrize(
    ("sentence", "text", "written"),
    [
        ("Look at the picture!", "Look at the picture.", []),
        ("Which star is near us?", "The sun is a star near us. Which one?", ["Which star is near us?"]),
        ("We need clean water to drink.", "All living things need clean water to live and to drink.", ["We need clean water to drink."]),
    ],
    ids=["same words", "words used apart", "most words in a row"],
)
def test_a_picture_sentence_is_written_only_when_the_page_text_lacks_it(sentence, text, written):
    page, _ = _picture_text(({"sentences": [sentence]}, _check(sentences=[sentence])), text=text)

    assert [block["text"] for block in page["layout"][2:]] == written and "page_flags" not in page


@pytest.mark.parametrize(("label", "again", "text"), [("Fig. 2", "", "Fig. 2: A star."), ("Fuel station", "Fuel", "Each car goes to a fuel station.")])
def test_a_label_without_a_second_reading_is_not_flagged_when_the_page_text_has_it(label, again, text):
    page, _ = _picture_text(({"label": label}, _check(label=again)), text=text)

    assert "page_flags" not in page and len(page["layout"]) == 2


def test_a_failed_check_publishes_no_text_of_the_picture():
    page, _ = _picture_text(({"label": "b.", "sentences": ["Which star is near?"]}, None))

    assert [block["text"] for block in page["layout"]] == ["Look at the picture.", ""]
    assert page["page_flags"][0]["reason"].endswith("b. / Which star is near?")


@pytest.mark.parametrize(
    ("text", "text_box", "again", "texts", "codes"),
    [
        ("Look.", (0, 0, 90, 10), "b.", ["Look.", "b.", ""], []),
        ("b.", (0, 85, 90, 95), "b.", ["b.", ""], []),
        ("b. Look.", (0, 85, 90, 95), "b.", ["b. Look.", ""], []),
        ("big", (0, 85, 90, 95), "b.", ["big", "b.", ""], []),
        ("b. Look.", (0, 0, 90, 10), "b.", ["b. Look.", "b.", ""], []),
        ("Look.", (0, 0, 90, 10), "", ["Look.", ""], ["picture_text_unread"]),
    ],
    ids=["missing", "beside", "in the text beside", "another word beside", "far away", "readings differ"],
)
def test_a_figure_label_is_written_once(text, text_box, again, texts, codes):
    page, _ = _picture_text(({"label": "b."}, _check(label=again)), text=text, text_box=text_box)

    assert [block["text"] for block in page["layout"]] == texts
    assert _codes(page, "page_flags") == codes


def test_a_label_that_two_pictures_carry_is_only_flagged():
    page, _ = _picture_text(*[({"label": "b."}, _check(label="b."))] * 2)

    assert [block["text"] for block in page["layout"]] == ["Look at the picture.", "", ""]
    assert page["page_flags"][0]["reason"].endswith("b. / b.")


def test_a_label_box_is_one_line_high_at_the_top_of_its_picture():
    page, _ = _picture_text(({"label": "b."}, _check(label="b.")))

    assert page["layout"][1]["bbox"] == [0, 100, 90, 110]


def test_a_picture_is_described_with_the_text_of_its_page_in_the_book_language():
    config = _step("Describe every picture")["config"]
    document = {**_picture_page(({}, None)), "metadata": {"book": {"language": "Hindi"}}}
    document["items"][1]["metadata"]["parent_id"] = "p1"

    (figure,) = jq.compile(config["foreach"]).input_value(document).all()

    assert jq.compile(config["context"]).input_value(figure).first() == "Book language: Hindi\n\nPage text: Look at the picture.\n"


def test_the_check_is_told_how_many_sentences_there_are_and_not_their_words():
    config = _step("Check every statement")["config"]
    document = _picture_page(({"sentences": ["Which star is near?"], "label": "b.", "statements": ["A star."]}, None), ({"kind": "code"}, None))

    (figure,) = jq.compile(config["foreach"]).input_value(document).all()
    context = jq.compile(config["context"]).input_value(figure).first()

    assert context == "Whole sentences printed in the figure: 1\n\nStatements:\n0: A star."


@pytest.mark.parametrize(("described", "accepted"), [({}, False), ({"statements": ["A."]}, True), ({"unreadable": True}, True), ({"kind": "code"}, True), ({"statements": ["A \x1cb\x1d."]}, False)])
def test_a_picture_needs_a_statement_unless_it_is_unreadable(described, accepted):
    assertions = _step("Describe every picture")["config"]["assertions"]

    assert all(jq.compile(assertion["expr"]).input_value({**_DESCRIBED, **described}).first() for assertion in assertions) is accepted


@pytest.mark.parametrize(
    ("page", "dropped", "levels"),
    [(1, [], [1, 2]), (1, ["b3"], [2, 1]), (1, ["b30"], [1, 2]), (2, [], [2, 2])],
)
def test_only_the_first_kept_heading_of_page_1_stays_at_level_1(page, dropped, levels):
    blocks = [_layout_block("b1", "figure", [0, 0, 9, 9]), _layout_block("b3", "heading", [0, 0, 9, 9], level=1), _layout_block("b4", "heading", [0, 0, 9, 9], level=1)]
    decisions = [{"id": b["id"], "action": "drop" if b["id"] in dropped else "keep"} for b in blocks]

    out = _applied([{"id": "p1", "metadata": {"page": page, "blocks": blocks, "decisions": decisions}}])[0]["metadata"]["blocks"]

    assert [b["level"] for b in out[1:]] == levels


def _flag_suggestions(blocks, corrections):
    return _with_corrections(blocks, [{**correction, "agreed": False} for correction in corrections])


def _block(block_id, text="", items=(), reason=""):
    return {"id": block_id, "type": "paragraph", "text": text, "items": list(items), "flags": [{"code": "decision", "step": "build_page", "reason": reason}] if reason else []}


def _proposal(found, replacement, block_id="b1", confidence="high", print_reading=None):
    return {
        "block_id": block_id,
        "found": found,
        "replacement": replacement,
        "print_reading": replacement if print_reading is None else print_reading,
        "confidence": confidence,
    }


_BOOK = [_block("b1", "एक प्रकार को रूलर और दूरी 100 cm"), _block("b2", "परकार से परकार बनाइए। The end.")]


def test_a_suggestion_whose_new_word_is_seen_twice_elsewhere_flags_the_block_and_keeps_its_text():
    blocks = _flag_suggestions(_BOOK, [_proposal("प्रकार को", "परकार को")])

    assert blocks[0]["flags"] == [{"code": "ocr_suggestion", "step": "ocr_suggestions", "reason": "OCR may differ from the print: प्रकार को -> परकार को"}]
    assert blocks[0]["text"] == _BOOK[0]["text"]
    assert blocks[1]["flags"] == []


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
        _proposal("The end.", "The end"),
        _proposal("Plants", "Plant", block_id="b2"),
        _proposal("प्रकार को", "परकार को", print_reading="प्रकार को"),
        _proposal("रूलर", "रूलरें"),
    ],
)
def test_a_suggestion_that_is_only_spacing_punctuation_unseen_or_unverified_is_ignored(proposal):
    assert [(block["text"], block["flags"]) for block in _flag_suggestions(_BOOK, [proposal])] == [(block["text"], []) for block in _BOOK]


@pytest.mark.parametrize(
    ("text", "found", "replacement"),
    [(r"$\frac{3}{6}$ में, 5 को", r"$\frac{3}{6}$", r"$\frac{5}{6}$"), ("3 को अंश", "3", "5"), ("100 cm", "100 cm", "1000 cm")],
)
def test_a_digit_the_ocr_misread_is_flagged(text, found, replacement):
    flags = _flag_suggestions([_block("b1", text)], [_proposal(found, replacement)])[0]["flags"]

    assert [flag["code"] for flag in flags] == ["ocr_suggestion"]


@pytest.mark.parametrize("correction", [_proposal("3", "5", confidence="low"), _proposal("3", "3"), _proposal("", "5")])
def test_a_correction_that_is_not_certain_or_changes_nothing_is_ignored(correction):
    page = {"id": "p1", "metadata": {"page": 2, "decisions": {"corrections": [correction], "blocks": []}, "blocks": []}}

    assert _transform("Apply the structure", {"items": [page]})["items"][0]["metadata"]["corrections"] == []


def test_md_table_keeps_a_cell_beyond_the_header_width():
    from app.remediation import render

    assert "| 3 | 4 | 5 | 6 |" in render.md_table(["a", "b", "c"], [["3", "4", "5", "6"]])


def test_a_table_with_a_header_and_no_rows_renders_its_header(tmp_path):
    block = {"id": "b1", "type": "table", "level": 0, "text": "", "items": [], "header": ["Root", "Stem"], "rows": [], "image_id": ""}
    page = {"id": "page-1", "content": "x", "encoding": "utf-8", "metadata": {"kind": "page", "page": 1, "remediation": {"blocks": [block], "removed_artifacts": []}}}

    render_remediation({"items": [page]}, tmp_path / "artifacts")

    assert "| Root | Stem |" in (tmp_path / "artifacts" / "raw.corrected.remediated.md").read_text(encoding="utf-8")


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
        "metadata": {"kind": "image", "page": 1, "content_path": str(image), "bbox": [0, 0, 64, 64], "accessibility": {"alt_text": alt}},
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


def _printed_labels(tmp_path, blocks):
    pages = [{"id": f"p{n}", "content": "x", "metadata": {"kind": "page", "page": n, "remediation": {"blocks": page, "removed_artifacts": []}}} for n, page in enumerate(blocks, 1)]
    render_remediation(_transform("Keep every printed list label", {"items": pages}), tmp_path / "artifacts")
    markdown_to_format((tmp_path / "artifacts" / "raw.corrected.remediated.md").read_text(encoding="utf-8"), "plain", tmp_path / "out.txt")
    return re.findall(r"^\s*(\S+)\s+item$", (tmp_path / "out.txt").read_text(encoding="utf-8"), re.MULTILINE)


def _list_block(markers, depths=None):
    return {"type": "list", "text": "", "items": ["item"] * len(markers), "markers": markers, "depths": depths or [0] * len(markers), "table_of": ""}


@pytest.mark.parametrize("split", ["one block", "own blocks", "own pages"])
@pytest.mark.parametrize(
    ("markers", "depths"),
    [
        (["4.", "6.", "7."], None),
        (["a.", "c."], None),
        (["a.", "b.", "4.", "5.", "6.", "7."], None),
        (["(a)", "(c)"], None),
        (["(a)", "(b)"], None),
        (["i.", "j."], None),
        (["i.", "ii."], None),
        (["1.", "2)"], None),
        (["क.", "ख.", "ग.", "घ."], None),
        (["१.", "२."], None),
        (["Q."], None),
        (["1.", "1."], None),
        (["3.", "a.", "b.", "4."], [0, 1, 1, 0]),
        (["4.", "a.", "b.", "6."], [0, 1, 1, 0]),
        (["1.", "1.", "2.", "2."], [0, 1, 1, 0]),
    ],
)
def test_printed_labels_survive_pandoc(tmp_path, markers, depths, split):
    whole = _list_block(markers, depths)
    single = [_list_block([marker], [depth]) for marker, depth in zip(markers, whole["depths"], strict=True)]
    pages = {"one block": [[whole]], "own blocks": [single], "own pages": [[block] for block in single]}[split]

    assert _printed_labels(tmp_path, pages) == markers


@pytest.mark.parametrize("label", ["4.", "(c)", "8)", "b.", "iv.", "(ii)"])
def test_a_label_that_starts_a_paragraph_survives_pandoc(tmp_path, label):
    blocks = [{"type": "paragraph", "text": f"{label} item"}, {"type": "paragraph", "text": "between"}, {"type": "paragraph", "text": f"{label} item"}]

    assert _printed_labels(tmp_path, [blocks]) == [label, label]


@pytest.mark.parametrize("silent", [{"type": "paragraph", "text": " ", "table_of": ""}, {"type": "paragraph", "text": "in a cell", "table_of": "t1"}])
def test_two_lists_with_nothing_printed_between_them_keep_their_labels(tmp_path, silent):
    table = {"id": "t1", "type": "table", "header": ["h"], "rows": [["c"]], "text": "", "table_of": ""}

    assert _printed_labels(tmp_path, [[table, _list_block(["1.", "2."]), silent | {"row": 1, "col": 0}, _list_block(["1.", "2."])]]) == ["1.", "2.", "1.", "2."]


def test_only_labels_that_count_up_stay_a_markdown_list():
    page = {"metadata": {"page": 1, "remediation": {"blocks": [_list_block(["1.", "2."]), {"type": "paragraph", "text": "x", "table_of": ""}, _list_block(["4.", "", "6.", "8."])]}}}

    out = _transform("Keep every printed list label", {"metadata": {"book": {}}, "items": [page]})
    blocks = out["items"][0]["metadata"]["remediation"]["blocks"]

    assert set(out) == {"metadata", "items"}
    assert [blocks[0]["markers"], blocks[2]["markers"]] == [["1.", "2."], ["4.", "", "6\\.", "8\\."]]


def _records(tmp_path, page):
    render_remediation({"items": [{"id": "p", "content": "", "metadata": {"kind": "page", "page": 3, **page}}]}, tmp_path / "artifacts")
    return [json.loads(line) for line in (tmp_path / "artifacts" / "remediated.unresolved.jsonl").read_text(encoding="utf-8").splitlines()]


def test_page_flags_become_one_record_each(tmp_path):
    flags = [{"code": "ocr_failed", "step": "ocr", "reason": "no text"}, {"code": "decision_failed", "step": "decisions", "reason": "check it"}]

    records = _records(tmp_path, {"page_flags": flags})

    assert [(r["page"], r["type"], r["reason"], r["needs_check"]) for r in records] == [(3, "ocr_failed", "no text", True), (3, "decision_failed", "check it", True)]


def test_removed_text_is_listed_without_asking_for_a_check(tmp_path):
    records = _records(tmp_path, {"remediation": {"blocks": [], "removed_artifacts": [{"kind": "print information", "value": "ISBN 978-93-5292-000-0"}]}})

    assert records == [{"page": 3, "type": "removed_text", "text": "ISBN 978-93-5292-000-0", "reason": "print information", "needs_check": False}]


def test_a_picture_keeps_its_print_size(tmp_path):
    image = tmp_path / "img-1.bin"
    image.write_bytes(_png((300, 300)))
    figure = {"id": "img-1", "metadata": {"kind": "image", "page": 1, "content_path": str(image), "bbox": [50, 50, 158, 158], "accessibility": {"alt_text": "x"}}}

    render_remediation({"items": [figure]}, tmp_path / "artifacts")

    assert Document(str(tmp_path / "artifacts" / "remediated.docx")).inline_shapes[0].width.inches == pytest.approx(1.5, abs=0.01)


def test_a_failed_structure_answer_keeps_every_block_and_flags_the_page():
    blocks = [_layout_block("b1", "paragraph", [0, 0, 9, 9], text="x"), _layout_block("b2", "paragraph", [0, 20, 9, 29], text="y")]
    decided = {"id": "p1", "metadata": {"page": 2, "blocks": blocks, "decisions": {"corrections": [], "blocks": [_decision("b1", action="drop"), _decision("b2")]}}}
    failed = {"id": "p2", "metadata": {"page": 3, "blocks": blocks, "decisions": None}}

    out = _transform("Flag what the output lacks", _transform("Apply the structure", {"metadata": {}, "items": [decided, failed]}))["items"]

    assert [[d["action"] for d in page["metadata"]["decisions"]] for page in out] == [["drop", "keep"], ["keep", "keep"]]
    assert [[flag["code"] for flag in page["metadata"].get("page_flags", [])] for page in out] == [[], ["decision_failed"]]


def _decision(block_id, colour_use="none", colour_words=(), **fields):
    return {"id": block_id, "action": "keep", "reason": "", "continues": "", "colour_use": colour_use, "colour_words": list(colour_words), **fields}


def _colour_page(blocks, decisions, **metadata):
    page = {"metadata": {"corrections": [], "decisions": [{"label_of": "", **decision} for decision in decisions], "remediation": {"blocks": blocks}, **metadata}}
    return _transform("Join a paragraph", _transform("Note the colour words", {"items": [page]}))["items"][0]


def _colour_block(block_id, kind="paragraph", **fields):
    return {"id": block_id, "type": kind, "text": "", "items": [], "header": [], "rows": [], "flags": [], "table_of": "", **fields}


def _colour_selection(page):
    return jq.compile(_step("Read the fill")["config"]["foreach"]).input_value({"metadata": {"book": {"language": "x"}}, "items": [page]}).all()


def _recoloured(page, changes):
    page["metadata"]["colour_marks"] = None if changes is None else {"tables": [], "changes": [dict(zip(("id", "found", "replacement"), change, strict=True), names_colour=True) for change in changes]}
    return _transform("Use the changes", {"items": [page]})["items"][0]["metadata"]["remediation"]["blocks"]


def _change_is_used(old, found, replacement, words=("red",)):
    (block,) = _recoloured(_colour_page([_colour_block("b1", text=old)], [_decision("b1", "pointer", words)]), [("b1", found, replacement)])
    assert (block["text"] == old) is ("colour_use" in [flag["code"] for flag in block["flags"]])
    return block["text"] != old


@pytest.mark.parametrize(
    ("old", "found", "replacement", "used"),
    [
        ("The red line of 5 cm in (a).", "red line", "top line", True),
        ("The red line of ५ cm.", "red line of ५", "top line of ६", False),
        ("The red line in (a).", "red line in (a)", "top line", False),
        ("The red triangle BAD.", "red triangle BAD", "triangle", False),
        ("The red triangle.", "red triangle", "triangle BAD", True),
        ("The line (red).", "(red)", "(top)", True),
        ("The red line.", "red line", "Red line on top", False),
        ("The red line.", "red", " ", False),
        ("The red line.", "blue line", "top line", False),
        ("The red line and the red box.", "red", "top", True),
        ("The red line is coloured.", "red", "top", False),
        ("The red lines—straight lines.", "red lines—straight lines", "top lines", False),
    ],
)
def test_a_colour_change_keeps_numbers_and_labels_and_fits_every_place(old, found, replacement, used):
    assert _change_is_used(old, found, replacement) is used


@pytest.mark.parametrize(("replacement", "used"), [("line that is nearest the top", False), ("line at the very top", True)])
def test_a_colour_change_that_adds_much_is_not_used(replacement, used):
    assert _change_is_used("Measure the red one.", "red", replacement) is used


@pytest.mark.parametrize(("new", "text"), [("lines", "The blue lines are short and the black lines are long."), ("top lines", "The top lines are short and the low lines are long.")])
def test_deleting_two_different_colours_is_not_used(new, text):
    old = "The blue lines are short and the black lines are long."
    page = _colour_page([_colour_block("b1", text=old)], [_decision("b1", "pointer", ["blue", "black"])])

    (block,) = _recoloured(page, [("b1", "blue lines", new), ("b1", "black lines", new.replace("top", "low"))])

    assert block["text"] == text
    assert [flag["code"] for flag in block["flags"]] == ["colour_use" if text == old else "colour_rewritten"]


@pytest.mark.parametrize(
    ("old", "changes", "used"),
    [
        ("The red box and the blue ring.", [("red box", "box"), ("blue ring", "ring")], True),
        ("The red box and the blue ring.", [("The red", "The"), ("the blue", "the")], True),
        ("Draw red box BAD, blue box ABE.", [("red box", "box"), ("blue box", "box")], True),
        ("Area of red box BAD, of blue box ABE.", [("of red", "of"), ("of blue", "of")], True),
        ("A red line and a blue line; look.", [("red line", "line"), ("blue line", "line")], False),
        ("A red line and a blue line; look.", [("A red", "A"), ("a blue", "A")], False),
    ],
)
def test_two_colours_are_left_out_only_when_the_things_stay_apart(old, changes, used):
    page = _colour_page([_colour_block("b1", text=old)], [_decision("b1", "pointer", ["red", "blue"])])

    (block,) = _recoloured(page, [("b1", *change) for change in changes])

    assert (block["text"] != old) is used


def test_a_colour_that_is_changed_in_one_place_only_stays_in_all():
    page = _colour_page([_colour_block("b1", text="A red line. The red lines are long.")], [_decision("b1", "pointer", ["red"])])

    (block,) = _recoloured(page, [("b1", "red lines", "top lines")])

    assert block["text"] == "A red line. The red lines are long."


def test_a_longer_found_text_is_changed_before_a_shorter_one_inside_it():
    page = _colour_page([_colour_block("b1", text="The red line. See the red line of (a).")], [_decision("b1", "pointer", ["red"])])

    (block,) = _recoloured(page, [("b1", "red line", "top line"), ("b1", "red line of (a)", "low line of (a)")])

    assert block["text"] == "The top line. See the low line of (a)."


def test_only_pointer_and_key_blocks_are_rewritten():
    uses = {"b1": "pointer", "b2": "key", "b3": "observation", "b4": "none"}
    page = _colour_page([_colour_block(b, text="red") for b in uses], [_decision(b, use, [] if use == "none" else ["red"]) for b, use in uses.items()])

    assert [target["id"] for target in _colour_selection(page)[0]["targets"]] == ["b1", "b2"]
    assert _colour_selection(_colour_page([_colour_block("b1", text="x")], [_decision("b1")])) == []


def test_a_change_reaches_the_cells_of_a_table():
    table = _colour_block("b1", "table", header=["red", "h"], rows=[["a", "red 2"], ["c"]])

    (block,) = _recoloured(_colour_page([table], [_decision("b1", "key", ["red"])]), [("b1", "red 2", "low 2"), ("b1", "red", "top")])

    assert (block["header"], block["rows"]) == (["top", "h"], [["a", "low 2"], ["c"]])
    assert block["flags"] == [{"code": "colour_rewritten", "step": "colour", "reason": "was: red / red 2"}]
    assert "colour_words" not in block


def test_an_observation_stays_and_is_flagged():
    page = _colour_page([_colour_block("b1", text="The litmus turns red.")], [_decision("b1", "observation", ["red"])])

    (block,) = _recoloured(page, None)

    assert block["text"] == "The litmus turns red."
    assert [flag["code"] for flag in block["flags"]] == ["colour_use"]


@pytest.mark.parametrize("changes", [None, []])
def test_a_failed_rewrite_keeps_the_text_and_flags_it(changes):
    (block,) = _recoloured(_colour_page([_colour_block("b1", text="The red line.")], [_decision("b1", "pointer", ["red"])]), changes)

    assert block["text"] == "The red line."
    assert [flag["code"] for flag in block["flags"]] == ["colour_use"]


def test_a_rewrite_reaches_a_caption_joined_to_its_figure():
    blocks = [_colour_block("b1", "figure", text="Red lines"), _colour_block("b3", text="the one"), _colour_block("b4", text="blue")]
    decisions = [_decision("b1"), _decision("b2", "key", ["Red"], label_of="b1"), _decision("b3"), _decision("b4", "pointer", ["blue"], continues="b3")]

    (item,) = _colour_selection(_colour_page(blocks, decisions))

    assert item["targets"] == [{"id": "b1", "strings": ["Red lines"], "colour_words": ["Red"]}, {"id": "b3", "strings": ["the one blue"], "colour_words": ["blue"]}]


def _cell(cell_id, fill="none", pictures=0, what="", drawn="none"):
    return {"id": cell_id, "fill": fill, "drawn": drawn, "pictures": pictures, "what": what}


def _look(look, mark="marked"):
    return {"look": look, "mark": mark}


def _marked(blocks, colour_use="pointer", **marks):
    table = {"table": "b1", "marks": [], "new_table_rows": [], "cells": [], **marks}
    page = {"metadata": {"colour_marks": {"tables": [table], "changes": []}, "decisions": [_decision("b9", colour_use, ["x"])], "remediation": {"blocks": [{**block, "colour_words": []} for block in blocks]}}}
    return _transform("Use the changes", {"items": [page]})["items"][0]["metadata"]["remediation"]["blocks"]


_ROW = _colour_block("b1", "table", rows=[["43", "79", ""]])


def test_marked_cells_carry_the_mark_in_the_text():
    (table,) = _marked([_ROW], marks=[_look("green")], cells=[_cell("b1.0.0"), _cell("b1.0.1", "green"), _cell("b1.0.2", "green"), _cell("b1.0.3"), _cell("b1.0.4")])

    assert table["rows"] == [["43", "79 (marked)", "(marked)"]]
    assert [flag["code"] for flag in table["flags"]] == ["cell_mark"]


def test_marks_of_a_table_that_is_not_named_leave_the_page_as_it_is():
    blocks = [{**_ROW, "row": -1}, _colour_block("b2", text="Look.", row=-1)]

    assert _marked(blocks, table="", cells=[_cell("b1.0.0")]) == blocks


def test_filled_cells_are_marked_also_when_most_cells_have_a_fill():
    (table,) = _marked([_ROW], marks=[_look("yellow")], cells=[_cell("b1.0.0", "yellow"), _cell("b1.0.1", "yellow"), _cell("b1.0.2")])

    assert table["rows"] == [["43 (marked)", "79 (marked)", ""]]


def test_a_fill_that_no_text_speaks_of_is_flagged_and_not_written():
    (table,) = _marked([_ROW], "none", marks=[_look("green")], cells=[_cell("b1.0.0"), _cell("b1.0.1", "green"), _cell("b1.0.2")])

    assert table["rows"] == _ROW["rows"]
    assert [flag["code"] for flag in table["flags"]] == ["cell_fill"]


def test_rings_and_fills_get_marks_of_their_own():
    (table,) = _marked([_ROW], "none", marks=[_look("green"), _look("ring", "ringed")], cells=[_cell("b1.0.0", drawn="ring"), _cell("b1.0.1", "green", drawn="ring"), _cell("b1.0.2"), _cell("b1.0.3")])
    (both,) = _marked([_ROW], marks=[_look("green"), _look("ring", "ringed")], cells=[_cell("b1.0.0", drawn="ring"), _cell("b1.0.1", "green", drawn="ring"), _cell("b1.0.2"), _cell("b1.0.3")])

    assert table["rows"] == [["43 (ringed)", "79 (ringed)", ""]]
    assert both["rows"] == [["43 (ringed)", "79 (marked, ringed)", ""]]


def test_no_mark_when_the_fill_means_nothing():
    assert _marked([_ROW], cells=[_cell("b1.0.0"), _cell("b1.0.1", "green"), _cell("b1.0.2")]) == [_ROW]


@pytest.mark.parametrize("pictures", [6, 4.5])
def test_counted_pictures_become_a_number_and_a_flag(pictures):
    cells = [_cell("b1.0.0", pictures=1, what="tractor"), _cell("b1.0.1"), _cell("b1.0.2", pictures=pictures, what="tractor")]

    (table,) = _marked([_ROW], cells=cells)

    assert table["rows"] == [["43", "79", f"{pictures} × tractor"]]
    assert [flag["code"] for flag in table["flags"]] == ["cell_picture_count"]


@pytest.mark.parametrize(
    ("cell", "pictures", "text"),
    [("▲ ▲ ▲", 2.5, "2.5 × child"), ("▲ ▲ ▲", 3, "▲ ▲ ▲"), ("▲ ▲ ▲", 0, "▲ ▲ ▲"), ("▲ 3", 2, "▲ 3"), ("| | |", 2, "| | |")],
)
def test_a_count_replaces_a_row_of_symbols_only_when_it_differs(cell, pictures, text):
    (table,) = _marked([_colour_block("b1", "table", rows=[["a", cell]])], cells=[_cell("b1.0.0"), _cell("b1.0.1", pictures=pictures, what="child")])

    assert table["rows"] == [["a", text]]
    assert [flag["reason"].endswith(cell) for flag in table["flags"]] == ([] if text == cell else [True])


def test_a_table_with_one_picture_in_a_cell_is_flagged_and_names_no_picture():
    (table,) = _marked([_ROW], cells=[_cell("b1.0.2", pictures=1, what="tractor")])

    assert table["rows"] == _ROW["rows"]
    assert [flag["code"] for flag in table["flags"]] == ["cell_picture_count"]


def test_a_cell_that_holds_a_figure_block_gets_no_count():
    figure = _colour_block("b2", "figure", table_of="b1", row=0, col=2)

    assert _marked([_ROW, figure], cells=[_cell("b1.0.2", pictures=1, what="tractor")]) == [_ROW, figure]


def test_a_table_with_two_printed_strips_is_split():
    table = _colour_block("b1", "table", header=["1", "2"], rows=[["3", "4"], ["5", "6"]])
    figure = _colour_block("b2", "figure", table_of="b1", row=2, col=0)

    first, second, moved = _marked([table, figure], new_table_rows=[1])

    assert (first["id"], first["header"], first["rows"]) == ("b1", ["1", "2"], [])
    assert (second["header"], second["rows"]) == ([], [["3", "4"], ["5", "6"]])
    assert (moved["table_of"], moved["row"]) == (second["id"], 1)


def _marks_page():
    return {"id": "p1", "metadata": {"decisions": [_decision("b2", "pointer", ["coloured"])], "remediation": {"blocks": [{**_ROW, "colour_words": [], "image_id": ""}]}}}


def _marks_are_accepted(**changes):
    config = _step("Read the fill")["config"]
    (item,) = jq.compile(config["foreach"]).input_value({"metadata": {"book": {"language": "x"}}, "items": [_marks_page()]}).all()
    table = {"table": "b1", "marks": [], "new_table_rows": [], "cells": [_cell(f"b1.0.{n}") for n in range(3)], **changes}
    return all(jq.compile(assertion["expr"], args={"item": item}).input_value({"tables": [table], "changes": []}).first() for assertion in config["assertions"])


@pytest.mark.parametrize(("ids", "accepted"), [(["b1.0.0", "b1.0.1", "b1.0.2"], True), (["b1.0.0", "b1.0.1"], False), (["b1.0.0", "b1.0.1", "b1.0.2", "b1.0.2"], False)])
def test_every_cell_id_is_needed_once(ids, accepted):
    assert _marks_are_accepted(cells=[_cell(i) for i in ids]) is accepted


@pytest.mark.parametrize(("mark", "accepted"), [("marked", True), ("Coloured", False), ("", False)])
def test_a_mark_is_a_word_that_names_no_colour(mark, accepted):
    assert _marks_are_accepted(marks=[_look("green", mark)]) is accepted


def test_two_looks_need_two_marks():
    assert _marks_are_accepted(marks=[_look("green"), _look("ring")]) is False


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


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("grade", "kept"),
    [("", ""), ("कक्षा 6", "कक्षा 6"), ("Class VI", "Class VI"), ("कक्षा 7", ""), ("7", "")],
)
async def test_a_grade_is_kept_only_when_the_pages_print_it_with_its_class_word(grade, kept):
    pages = [model.KnowledgeItem(content=model.ByteContent.from_text(text, "text/markdown")) for text in ("अध्याय 7\nविज्ञान, कक्षा 6", "Science, CLASS VI")]
    ctx = SimpleNamespace(metadata={"book": {"grade": grade}}, items=pages)

    await TransformAgent(**_step("Clear a grade")["config"]).run(ctx)

    assert ctx.metadata["book"]["grade"] == kept


@pytest.mark.parametrize(("chosen", "code"), [("auto", "hi"), ("or", "or")])
def test_the_chosen_language_is_the_alt_text_language(chosen, code):
    transform = _step("Clear a grade")["config"]["value"].replace("${.config.language}", chosen)
    book = {"grade": "", "language": "Hindi", "language_code": "hi"}

    out = jq.compile(transform).input_value({"metadata": {"book": book}, "items": []}).first()["metadata"]["book"]

    assert out["language_code"] == code
    assert (out["language"] == "Hindi") == (chosen == "auto")


def test_the_title_is_the_highest_heading_of_page_1_even_after_a_smaller_one():
    blocks = [_layout_block("b1", "heading", [0, 0, 9, 9], level=2), _layout_block("b2", "heading", [0, 0, 9, 9], level=1)]

    out = _applied([{"id": "p1", "metadata": {"page": 1, "blocks": blocks, "decisions": []}}])[0]["metadata"]["blocks"]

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
    from app.remediation import render

    out = tmp_path / "out.docx"
    render.markdown_to_format(source, "docx", out)
    render.fix_word_equations(out)

    body = Document(str(out)).element.body
    found = body.xpath(".//m:eqArr/m:e | .//m:mr/m:e") or body.xpath(".//m:oMath")

    assert ["".join(row.itertext()) for row in found] == rows
