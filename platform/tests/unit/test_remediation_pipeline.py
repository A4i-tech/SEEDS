from __future__ import annotations

import asyncio
import base64
import re
import zipfile
from pathlib import Path

import pytest
import yaml
from omni_ingest.core import tracing
from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.sdk.trace.export import SimpleSpanProcessor
from opentelemetry.sdk.trace.export.in_memory_span_exporter import InMemorySpanExporter

from app.remediation import render
from app.remediation import run_pipeline as pipeline_mod
from app.remediation.detect_language import normalize_language_name

_PNG = base64.b64decode(
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNk+M9QDwADhgGAWjR9awAAAABJRU5ErkJggg=="
)


def test_as_jpeg_returns_truthful_extension_for_real_images():
    data, ext = render.as_jpeg(_PNG)
    assert ext == "jpg"
    assert data[:3] == b"\xff\xd8\xff"

    data, ext = render.as_jpeg(data)
    assert ext == "jpg"
    assert data[:3] == b"\xff\xd8\xff"


def test_as_jpeg_sniffs_format_when_conversion_fails(monkeypatch):
    def boom(*args, **kwargs):
        raise RuntimeError("cannot decode")

    monkeypatch.setattr(render.Image, "open", boom)

    assert render.as_jpeg(b"\x89PNG\r\n\x1a\nrest")[1] == "png"
    assert render.as_jpeg(b"\xff\xd8\xff\xe0rest")[1] == "jpg"
    assert render.as_jpeg(b"GIF89a-rest")[1] == "gif"
    assert render.as_jpeg(b"RIFF\x00\x00\x00\x00WEBPrest")[1] == "webp"


def test_as_jpeg_refuses_to_mislabel_unknown_bytes(monkeypatch):
    def boom(*args, **kwargs):
        raise RuntimeError("cannot decode")

    monkeypatch.setattr(render.Image, "open", boom)

    with pytest.raises(RuntimeError):
        render.as_jpeg(b"definitely-not-an-image")


def test_normalize_language_name_matches_whole_tokens_only():
    assert normalize_language_name("korean") != "Odia"
    assert normalize_language_name("Korean") != "Odia"
    assert normalize_language_name("chinese") != "Hindi"
    assert normalize_language_name("Origin") != "Odia"


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        ("Tamil", "Tamil"),
        ("हिन्दी", "Hindi"),
        ("ta", "Tamil"),
        ("kn", "Kannada"),
        ("or", "Odia"),
        ("odia", "Odia"),
        ("বাংলা", "Bengali"),
    ],
)
def test_normalize_language_name_resolves_real_names(value, expected):
    assert normalize_language_name(value) == expected


def test_markdown_to_format_passes_standalone_and_resource_path(monkeypatch, tmp_path):
    captured: dict[str, object] = {}

    def fake_convert(text, to, format, outputfile, extra_args=None):
        captured.update(text=text, to=to, format=format, outputfile=outputfile, extra_args=extra_args)

    monkeypatch.setattr(render.pypandoc, "convert_text", fake_convert)

    root = tmp_path / "assets"
    ref = tmp_path / "ref.docx"
    render.markdown_to_format("# Title", "docx", tmp_path / "out.docx", resource_root=root, reference_docx=ref)

    assert captured["text"] == "# Title"
    assert captured["to"] == "docx"
    assert captured["format"] == "markdown+tex_math_dollars-raw_tex-raw_html"
    assert "--standalone" in captured["extra_args"]
    assert f"--resource-path={root}" in captured["extra_args"]
    assert f"--reference-doc={ref}" in captured["extra_args"]


@pytest.mark.parametrize(
    ("line", "alt_text"),
    [
        ('![](images/a.png){alt="Long alt"}', "Long alt"),
        ('![Fig. 5.1: Cap](images/a.png){alt="Long alt"}', "Long alt"),
    ],
)
def test_markdown_to_format_keeps_the_alt_text_in_the_word_file(tmp_path, line, alt_text):
    from PIL import Image

    (tmp_path / "images").mkdir()
    Image.new("RGB", (20, 20), "red").save(tmp_path / "images" / "a.png")
    out = tmp_path / "out.docx"
    render.markdown_to_format(line, "docx", out, resource_root=tmp_path)
    xml = zipfile.ZipFile(out).read("word/document.xml").decode()
    assert re.findall(r'<wp:docPr[^>]*descr="([^"]*)"', xml) == [alt_text]


def test_markdown_to_format_keeps_a_qr_link_as_a_working_link_in_the_word_file(tmp_path):
    out = tmp_path / "out.docx"
    render.markdown_to_format("[Scan for more](http://epathshala.nic.in/QR/?id=0680CH19)", "docx", out)
    archive = zipfile.ZipFile(out)
    assert re.findall(r"<w:hyperlink [^>]*>", archive.read("word/document.xml").decode())
    assert "http://epathshala.nic.in/QR/?id=0680CH19" in archive.read("word/_rels/document.xml.rels").decode()


def _plain_docx(tmp_path):
    out = tmp_path / "plain.docx"
    render.markdown_to_format("# Title\n\nHello world", "docx", out)
    return out


def test_add_page_numbers_puts_a_centred_page_field_in_the_footer(tmp_path):
    from docx import Document
    from docx.enum.text import WD_ALIGN_PARAGRAPH

    path = _plain_docx(tmp_path)
    render.add_page_numbers(path)
    footer = Document(str(path)).sections[0].footer.paragraphs[0]
    assert footer.alignment == WD_ALIGN_PARAGRAPH.CENTER
    assert "PAGE" in footer._p.xml


def test_add_page_numbers_leaves_the_body_unchanged(tmp_path):
    from docx import Document

    path = _plain_docx(tmp_path)
    before = [paragraph.text for paragraph in Document(str(path)).paragraphs]
    render.add_page_numbers(path)
    assert [paragraph.text for paragraph in Document(str(path)).paragraphs] == before == ["Title", "Hello world"]


def test_add_page_numbers_fails_when_there_is_no_section_to_hold_the_footer(tmp_path):
    path = _plain_docx(tmp_path)
    with zipfile.ZipFile(path) as source:
        parts = {name: source.read(name) for name in source.namelist()}
    parts["word/document.xml"] = re.sub(rb"<w:sectPr>.*?</w:sectPr>", b"", parts["word/document.xml"], flags=re.DOTALL)
    with zipfile.ZipFile(path, "w") as target:
        for name, data in parts.items():
            target.writestr(name, data)
    with pytest.raises(RuntimeError, match="no section properties"):
        render.add_page_numbers(path)


def test_markdown_to_format_omits_resource_path_when_absent(monkeypatch, tmp_path):
    captured: dict[str, object] = {}

    def fake_convert(text, to, format, outputfile, extra_args=None):
        captured["extra_args"] = extra_args

    monkeypatch.setattr(render.pypandoc, "convert_text", fake_convert)
    render.markdown_to_format("x", "latex", tmp_path / "out.tex")

    assert captured["extra_args"] == ["--standalone"]


def test_render_remediation_raises_and_removes_docx_on_pandoc_failure(monkeypatch, tmp_path):
    def boom(*args, **kwargs):
        raise RuntimeError("pandoc broke")

    monkeypatch.setattr(render.pypandoc, "convert_text", boom)

    ctx = {
        "items": [
            {
                "id": "page-1",
                "content": "Some text",
                "metadata": {
                    "kind": "page",
                    "page": 1,
                    "remediation": {"blocks": [{"type": "paragraph", "text": "Body"}]},
                },
            }
        ]
    }

    out_dir = tmp_path / "artifacts"
    with pytest.raises(RuntimeError, match="DOCX compilation failed"):
        render.render_remediation(ctx, out_dir)

    assert not (out_dir / "remediated.docx").exists()


class _FakeRunner:
    def __init__(self, run):
        self.run = run
        self.steps = []
        self.step_descriptions = {}

    async def flatten(self, ctx):
        from dataclasses import replace

        from omni_ingest.core.model import ByteContent, ResolvedResource

        yield replace(ctx, resource=ResolvedResource(uri="in.txt", content=ByteContent.from_bytes(b"x")))


def _patch_runner(monkeypatch, run):
    import app.remediation.run_pipeline as pipeline_mod

    monkeypatch.setattr(pipeline_mod, "create_pipeline_from_config", lambda *a, **k: _FakeRunner(run))
    return pipeline_mod


@pytest.mark.asyncio
async def test_run_pipeline_forwards_progress_and_returns_context(tmp_path, monkeypatch):
    from omni_ingest.core import event
    from omni_ingest.core.model import StepResult, StepStatus

    async def run(ctx):
        step = object()
        event.publish(event.PipelineStepBeginEvent(run_id=ctx.run_id, tenant_id=ctx.tenant_id, step_name="ocr", step=step))
        await asyncio.sleep(0)
        event.publish(event.PipelineStepBeginEvent(run_id=object(), tenant_id=ctx.tenant_id, step_name="other-job", step=step))
        await asyncio.sleep(0)
        return [StepResult(status=StepStatus.SUCCESS)]

    pipeline_mod = _patch_runner(monkeypatch, run)
    seen: list[dict] = []

    async def on_progress(evt):
        seen.append(evt)

    out = await pipeline_mod.run_pipeline(tmp_path / "p.yaml", tmp_path / "in.txt", tmp_path, {}, on_progress=on_progress, job_id="j")

    assert [e["step_name"] for e in seen] == ["ocr"]
    assert out["metadata"]["workspace"] == str(tmp_path)
    assert out["metadata"]["trace_session"] == "j"


@pytest.mark.asyncio
async def test_run_pipeline_failure_names_step_and_run_id(tmp_path, monkeypatch):
    from omni_ingest.core import event
    from omni_ingest.core.model import StepResult, StepStatus

    async def run(ctx):
        event.publish(event.PipelineStepBeginEvent(run_id=ctx.run_id, tenant_id=ctx.tenant_id, step_name="extract", step=object()))
        await asyncio.sleep(0)
        return [StepResult(status=StepStatus.FAILURE, error="boom")]

    pipeline_mod = _patch_runner(monkeypatch, run)

    with pytest.raises(RuntimeError, match=r"extract.*boom.*run ID"):
        await pipeline_mod.run_pipeline(tmp_path / "p.yaml", tmp_path / "in.txt", tmp_path, {}, job_id="j")


@pytest.mark.asyncio
async def test_run_pipeline_cancel_stops_run(tmp_path, monkeypatch):
    started = asyncio.Event()

    async def run(ctx):
        started.set()
        await asyncio.sleep(30)

    pipeline_mod = _patch_runner(monkeypatch, run)
    task = asyncio.create_task(pipeline_mod.run_pipeline(tmp_path / "p.yaml", tmp_path / "in.txt", tmp_path, {}, job_id="j"))
    await started.wait()
    task.cancel()

    with pytest.raises(asyncio.CancelledError):
        await task


@pytest.mark.asyncio
async def test_detach_content_writes_under_workspace(tmp_path):
    from omni_ingest.core.model import ByteContent, KnowledgeItem, ResolvedResource
    from omni_ingest.core.pipeline import IngestionContext

    from app.remediation.detach_content import DetachContentAgent

    image = KnowledgeItem(content=ByteContent.from_bytes(b"img-bytes", "image/png"), metadata={"kind": "image"})
    ctx = IngestionContext(resource=ResolvedResource(uri="in.pdf", content=ByteContent.from_bytes(b"pdf")), items=[image], metadata={"workspace": str(tmp_path)})

    await DetachContentAgent().run(ctx)

    assert (tmp_path / "out" / "detached").is_dir()
    assert ctx.resource.content.data == b""
    assert image.content.data == b""
    assert Path(image.metadata["content_path"]).read_bytes() == b"img-bytes"


@pytest.mark.asyncio
async def test_run_pipeline_times_out(tmp_path, monkeypatch):
    async def run(ctx):
        await asyncio.sleep(30)

    pipeline_mod = _patch_runner(monkeypatch, run)

    with pytest.raises(RuntimeError, match="timed out"):
        await pipeline_mod.run_pipeline(tmp_path / "p.yaml", tmp_path / "in.txt", tmp_path, {}, timeout=0.2, job_id="j")


def test_figure_block_with_an_unknown_id_is_recorded_as_missing_and_no_other_figure_is_guessed():
    figures = {"fig-a": {"page": 1, "src": "images/a.png", "alt_text": "A"}}
    unresolved = []
    builder = render._MarkdownBuilder(figures, [], unresolved)
    builder.emit_block_figure(1, "garbled-id", "")

    assert [record["type"] for record in unresolved] == ["missing_figure"]
    assert "images/a.png" not in builder.body("")


def test_page_without_ocr_text_drops_invented_text_blocks():
    corpus = render._Corpus()
    corpus.raw_pages.append((1, "<image\nid='a'/>\n\n<image id='b'/>"))
    corpus.pages.append((1, {"blocks": [
        {"type": "heading", "level": 1, "text": "Physical Quantities"},
        {"type": "paragraph", "text": "Invented body"},
    ]}))

    body = render._build_remediated_body(corpus, [], "")

    assert "Physical Quantities" not in body
    assert corpus.unresolved_records[0]["type"] == "invented_text"


def test_page_missing_a_raw_line_gets_missing_content_record():
    corpus = render._Corpus()
    corpus.raw_pages.append((1, "Water is a liquid at room temperature.\n\nBoil the water first."))
    corpus.pages.append((1, {"blocks": [{"type": "paragraph", "text": "Water is a liquid at room temperature."}]}))

    render._build_remediated_body(corpus, [], "")

    assert [r["type"] for r in corpus.unresolved_records] == ["missing_content"]
    assert "Boil" in corpus.unresolved_records[0]["text"]


def test_page_markers_and_spoken_notes_do_not_reach_the_document(tmp_path):
    out = tmp_path / "out.txt"
    render.markdown_to_format("<!-- page 1 -->\n\nHello\n\n<!-- spoken: x\nplus y -->\n\nBye", "plain", out)
    text = out.read_text(encoding="utf-8")
    assert "<!" not in text
    assert "page 1" not in text
    assert "Hello" in text
    assert "Bye" in text


def test_mathml_becomes_tex_math_not_visible_tags(tmp_path):
    out = tmp_path / "out.tex"
    mathml = '<math display="block"><mrow><mn>3</mn><mi>x</mi><mo>=</mo><mn>12</mn></mrow></math>'
    render.markdown_to_format(f"Solve:\n\n{mathml}", "latex", out)
    text = out.read_text(encoding="utf-8")
    assert "<mo>" not in text
    assert "3x = 12" in text


# An mfrac with three children is invalid MathML. Pandoc cannot read it.
_BROKEN_MFRAC = (
    '<math xmlns="http://www.w3.org/1998/Math/MathML"><mi>Speed</mi><mo>=</mo><mfrac><mrow><mi>Total</mi>'
    "<mi>distance</mi></mrow><mi>Time</mi><mo> </mo><mi>required</mi></mfrac></math>"
)


def test_unreadable_mathml_falls_back_to_the_spoken_note(tmp_path):
    out = tmp_path / "out.txt"
    note = "<!-- spoken: Speed equals total distance divided by time required -->"
    render.markdown_to_format(f"<!-- page 12 -->\n\nMaths\n\n{_BROKEN_MFRAC}\n{note}\n", "plain", out)
    text = out.read_text(encoding="utf-8")
    assert "Speed equals total distance divided by time required" in text
    assert "<" not in text
    assert "page 12" not in text


def test_unreadable_mathml_with_no_spoken_note_keeps_its_words(tmp_path):
    out = tmp_path / "out.txt"
    render.markdown_to_format(_BROKEN_MFRAC, "plain", out)
    text = out.read_text(encoding="utf-8")
    assert "<" not in text
    assert "Speed = Total distance Time required" in text


def _cell_figure_corpus(header: list[str], cells: list[tuple[int, int]]) -> render._Corpus:
    corpus = render._Corpus()
    corpus.raw_pages.append((1, "Tools\n\nspade\n\nrake"))
    corpus.figures = {
        "fig-1": {"page": 1, "src": "images/1.png", "image_name": "1.png", "alt_text": "A spade", "kind": "figure"},
        "fig-2": {"page": 1, "src": "images/2.png", "image_name": "2.png", "alt_text": "A rake", "kind": "figure"},
    }
    corpus.pages.append((1, {"blocks": [
        {"id": "b1", "type": "table", "header": header, "rows": [["1. spade", "", "digs"], ["2. rake", "", "rakes"]]},
        {"id": "b2", "type": "figure", "image_id": "fig-1", "table_of": "b1", "row": cells[0][0], "col": cells[0][1]},
        {"id": "b3", "type": "figure", "image_id": "fig-2", "table_of": "b1", "row": cells[1][0], "col": cells[1][1]},
    ]}))
    return corpus


def test_a_figure_placed_in_a_table_cell_is_rendered_in_that_cell():
    body = render._build_remediated_body(_cell_figure_corpus(["Tool", "Picture", "Use"], [(1, 1), (2, 1)]), [], "")

    assert '| 1. spade | ![](images/1.png){alt="A spade"} | digs |' in body
    assert '| 2. rake | ![](images/2.png){alt="A rake"} | rakes |' in body
    assert body.count("images/1.png") == 1


def test_a_table_without_a_header_row_is_still_a_markdown_table_with_a_blank_header():
    body = render._build_remediated_body(_cell_figure_corpus([], [(0, 1), (1, 1)]), [], "")

    assert "<table" not in body
    assert "|  |  |  |\n| --- | --- | --- |" in body
    assert '| 1. spade | ![](images/1.png){alt="A spade"} | digs |' in body
    assert '| 2. rake | ![](images/2.png){alt="A rake"} | rakes |' in body


def test_a_figure_keeps_the_text_already_in_its_cell():
    corpus = _cell_figure_corpus(["Tool", "Picture", "Use"], [(1, 0), (2, 1)])

    body = render._build_remediated_body(corpus, [], "")

    assert '| 1. spade ![](images/1.png){alt="A spade"} |  | digs |' in body


def test_a_qr_link_placed_in_a_table_cell_is_rendered_in_that_cell():
    corpus = _cell_figure_corpus(["Tool", "Picture", "Use"], [(1, 1), (2, 1)])
    corpus.pages[0][1]["blocks"][2] = {"id": "b3", "type": "paragraph", "text": "[Scan](http://a.example)\n[http://b.example](http://b.example)", "image_id": "", "table_of": "b1", "row": 2, "col": 2}

    body = render._build_remediated_body(corpus, [], "")

    assert "| 2. rake |  | rakes [Scan](http://a.example) [http://b.example](http://b.example) |" in body
    assert body.count("http://a.example") == 1


def test_a_figure_that_points_at_a_missing_table_stays_loose():
    corpus = _cell_figure_corpus(["Tool", "Picture", "Use"], [(1, 1), (2, 1)])
    corpus.pages[0][1]["blocks"][1]["table_of"] = "gone"

    body = render._build_remediated_body(corpus, [], "")

    assert "| 1. spade |  | digs |" in body
    assert body.count("images/1.png") == 1


def test_decorative_figure_is_kept_with_empty_alt_and_recorded():
    figures = {"fig-a": {"page": 3, "src": "images/a.png", "image_name": "a.png", "alt_text": "A banner", "kind": "decorative"}}
    records: list[dict[str, object]] = []
    builder = render._MarkdownBuilder(figures, records, [])
    builder.emit_block_figure(3, "fig-a", "")

    assert builder.body("") == '![](images/a.png){alt=""}\n'
    assert records == [{"page": 3, "rule": "decorative_figure", "image_id": "fig-a", "image_name": "a.png"}]


def test_table_with_one_repeated_cell_text_is_flagged_as_possibly_invented():
    corpus = render._Corpus()
    corpus.raw_pages.append((1, "Braille"))
    corpus.pages.append((1, {"blocks": [{"type": "table", "header": ["a", "b"], "rows": [["• ○", "• ○"], ["• ○", "• ○"], ["• ○", "x"]]}]}))

    render._build_remediated_body(corpus, [], "")

    assert [r["type"] for r in corpus.unresolved_records if r["type"] == "table"] == ["table"]


def test_run_pipeline_exports_one_named_span_per_step_under_the_job(monkeypatch, tmp_path):
    exporter, provider = InMemorySpanExporter(), TracerProvider()
    provider.add_span_processor(SimpleSpanProcessor(exporter))
    monkeypatch.setattr(tracing, "_tracer", tracing._tracer)
    tracing.set_tracer_provider(provider)
    monkeypatch.setattr(pipeline_mod, "setup_tracing", lambda: None)
    pipeline = tmp_path / "job.yaml"
    pipeline.write_text(
        "pipeline_id: job\ndomain_profile: test\ninput_modality: document\nsteps:\n"
        "  - agent: transform\n    name: first\n    config: {value: '.metadata.a = 1'}\n"
        "  - agent: transform\n    name: second\n    config: {value: 'error(\"page text\")'}\n"
    )

    with pytest.raises(RuntimeError):
        asyncio.run(pipeline_mod.run_pipeline(pipeline, pipeline, tmp_path, {}, job_id="job-1"))

    spans = {s.name: s for s in exporter.get_finished_spans()}
    assert set(spans) == {"job", "first", "second"}
    assert spans["first"].parent.span_id == spans["second"].parent.span_id == spans["job"].context.span_id
    assert all(s.attributes["session.id"] == "job-1" for s in spans.values())
    assert [spans[n].status.status_code.name for n in ("first", "second", "job")] == ["UNSET", "ERROR", "ERROR"]
    assert not any(s.events for s in spans.values())


def test_every_pipeline_step_has_its_own_name():
    for path in Path(pipeline_mod.__file__).parent.glob("textbook_*.yaml"):
        names = [step.get("name") for step in yaml.safe_load(path.read_text(encoding="utf-8"))["steps"]]
        assert all(names) and len(names) == len(set(names)), path.name
