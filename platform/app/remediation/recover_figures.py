from __future__ import annotations

import uuid

from omni_ingest.core.model import (
    ByteContent,
    KnowledgeItem,
    ResolvedResource,
    Step,
    StepResult,
    StepStatus,
)
from omni_ingest.core.pipeline import IngestionContext, register_step
from omni_ingest.pdf import Pdf

ENGINE_NAME = "recover_figures"
DPI = 240
MIN_PAGE_SHARE = 0.001
MAX_PAGE_SHARE = 0.8
COVERED_SHARE = 0.5


def area(box: tuple[float, float, float, float]) -> float:
    return max(box[2] - box[0], 0) * max(box[3] - box[1], 0)


class RecoverFiguresAgent(Step):
    async def run(self, ctx: IngestionContext[ResolvedResource]) -> StepResult:
        copies = {item.metadata["page_item_id"]: item for item in ctx.items if item.metadata.get("kind") == "page_image"}
        added = []
        for page in ctx.items:
            if page.metadata.get("kind") in ("image", "page_image"):
                continue
            ocr_figures = [item for item in ctx.items if item.metadata.get("kind") == "image" and item.metadata["parent_id"] == str(page.id)]
            recovered = []
            with Pdf.open(await copies[str(page.id)].content.read(ctx)) as pdf:
                pdf_page = pdf.page(0)
                covered = []
                for figure in ocr_figures:
                    scale = pdf_page.rect[2] / figure.metadata["page_dimensions"]["width"]
                    covered.append(tuple(value * scale for value in figure.metadata["bbox"]))
                for box in sorted(pdf_page.image_boxes(), key=lambda b: (b[1], b[0])):
                    if not MIN_PAGE_SHARE * area(pdf_page.rect) <= area(box) <= MAX_PAGE_SHARE * area(pdf_page.rect):
                        continue
                    if any(area((max(box[0], c[0]), max(box[1], c[1]), min(box[2], c[2]), min(box[3], c[3]))) > COVERED_SHARE * area(box) for c in covered):
                        continue
                    figure_id = uuid.uuid4()
                    added.append(
                        KnowledgeItem(
                            id=figure_id,
                            content=ByteContent.from_bytes(pdf_page.render_png(box, DPI), content_type="image/png", content_encoding="binary"),
                            tenant_id=page.tenant_id,
                            source_uri=page.source_uri,
                            metadata={"kind": "image", "parent_id": str(page.id), "page": page.metadata["page"], "bbox": [round(v, 3) for v in box], "source": "pdf"},
                        )
                    )
                    recovered.append(str(figure_id))
            if recovered:
                text = await page.content.decode(ctx)
                markers = [f'<image id="{figure_id}"/>' for figure_id in recovered]
                page.content = ByteContent.from_bytes("\n\n".join([text, *markers]).encode(), content_type="text/markdown")
            page.metadata["recovered_figures"] = recovered
        ctx.items = [*ctx.items, *added]
        return StepResult(status=StepStatus.SUCCESS, items=ctx.items)


register_step(ENGINE_NAME, RecoverFiguresAgent)
