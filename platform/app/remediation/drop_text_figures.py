from __future__ import annotations

import string

from omni_ingest.core.model import ByteContent, ResolvedResource, Step, StepResult, StepStatus
from omni_ingest.core.ocr import OcrBuilderParams, OcrOutputFormat
from omni_ingest.core.pipeline import IngestionContext, register_step
from pydantic import BaseModel

from app.remediation.recover_figures import COVERED_SHARE, area

ENGINE_NAME = "drop_text_figures"
MIN_SHARE = 0.7
PUNCTUATION = string.punctuation + "“”‘’—–•"


def words(text: str) -> list[str]:
    return [word for word in (token.strip(PUNCTUATION) for token in text.lower().split()) if word]


def points(figure) -> tuple[float, float, float, float]:
    if figure.metadata.get("source") == "pdf":
        return tuple(figure.metadata["bbox"])
    scale = 72 / figure.metadata["page_dimensions"]["dpi"]
    return tuple(value * scale for value in figure.metadata["bbox"])


class DropTextFiguresAgent(BaseModel, Step):
    engine: str

    async def run(self, ctx: IngestionContext[ResolvedResource]) -> StepResult:
        pages = [item for item in ctx.items if item.metadata.get("kind") not in ("image", "page_image")]
        dropped = {}
        for page in pages:
            figures = [item for item in ctx.items if item.metadata.get("kind") == "image" and item.metadata["parent_id"] == str(page.id)]
            boxes = {figure.id: points(figure) for figure in figures}
            for figure in figures:
                for other in figures:
                    overlap = (
                        max(boxes[figure.id][0], boxes[other.id][0]),
                        max(boxes[figure.id][1], boxes[other.id][1]),
                        min(boxes[figure.id][2], boxes[other.id][2]),
                        min(boxes[figure.id][3], boxes[other.id][3]),
                    )
                    if area(boxes[other.id]) < area(boxes[figure.id]) and area(overlap) >= COVERED_SHARE * area(boxes[other.id]):
                        dropped[figure.id] = (page, "contained a smaller figure")
                        break

        remaining = [
            (page, item)
            for page in pages
            for item in ctx.items
            if item.metadata.get("kind") == "image"
            and item.metadata["parent_id"] == str(page.id)
            and item.id not in dropped
            and item.metadata["figure_kind"]["kind"] == "text_only"
        ]
        by_content = {id(item.content): (page, item) for page, item in remaining}
        ocr = ctx.ocr_factory(self.engine, OcrBuilderParams(ctx=ctx, format=OcrOutputFormat.MARKDOWN, concurrency=4))

        async def contents():
            for _, item in remaining:
                yield item.content

        page_words = {page.id: set(words(await page.content.decode(ctx))) for page in pages}
        async for source, changed in ocr(contents()):
            page, item = by_content[id(source)]
            crop = words((await changed.read(ctx)).decode())
            if crop and sum(word in page_words[page.id] for word in crop) >= MIN_SHARE * len(crop):
                dropped[item.id] = (page, "only repeats the page text")

        for page in pages:
            page.metadata["dropped_figures"] = [{"id": str(figure_id), "reason": reason} for figure_id, (owner, reason) in dropped.items() if owner is page]
            page.metadata["recovered_figures"] = [figure_id for figure_id in page.metadata["recovered_figures"] if figure_id not in {str(i) for i in dropped}]
            text = await page.content.decode(ctx)
            for figure_id in dropped:
                text = text.replace(f'<image id="{figure_id}"/>', "")
            if text != await page.content.decode(ctx):
                page.content = ByteContent.from_bytes(text.encode(), content_type="text/markdown")
        ctx.items = [item for item in ctx.items if item.id not in dropped]
        return StepResult(status=StepStatus.SUCCESS, items=ctx.items)


register_step(ENGINE_NAME, DropTextFiguresAgent)
