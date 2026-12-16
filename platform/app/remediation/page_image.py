from __future__ import annotations

from omni_ingest.core.model import KnowledgeItem, ResolvedResource, Step, StepResult, StepStatus
from omni_ingest.core.pipeline import IngestionContext, register_step

ENGINE_NAME = "page_image"


class PageImageAgent(Step):
    async def run(self, ctx: IngestionContext[ResolvedResource]) -> StepResult:
        page_images = [
            KnowledgeItem(
                content=page.content,
                tenant_id=page.tenant_id,
                source_uri=page.source_uri,
                metadata={"kind": "page_image", "page": page.metadata["page"], "page_item_id": str(page.id)},
            )
            for page in ctx.items
        ]
        ctx.items = [*ctx.items, *page_images]
        return StepResult(status=StepStatus.SUCCESS, items=ctx.items)


register_step(ENGINE_NAME, PageImageAgent)
