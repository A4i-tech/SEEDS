from __future__ import annotations

from collections import Counter

from omni_ingest.core.model import ResolvedResource, Step, StepResult, StepStatus
from omni_ingest.core.pipeline import IngestionContext, register_step
from pydantic import BaseModel

from app.remediation.parse_page import MARKER

ENGINE_NAME = "build_page"


class BuildPageAgent(BaseModel, Step):
    async def run(self, ctx: IngestionContext[ResolvedResource]) -> StepResult:
        for item in ctx.items:
            if item.metadata.get("kind") in ("image", "page_image"):
                continue
            page = item.metadata["page"]
            text = await item.content.decode(ctx)
            source = " ".join(text.split())
            blocks = item.metadata["blocks"]
            ids = [decision["id"] for decision in item.metadata["decisions"]]
            decisions_by_id = {decision["id"]: decision for decision in item.metadata["decisions"]}
            if repeated := sorted({i for i, count in Counter(ids).items() if count > 1}):
                raise RuntimeError(f"Page {page}: decisions repeat block ids {repeated}")
            if unknown := sorted(set(ids) - {block["id"] for block in blocks}):
                raise RuntimeError(f"Page {page}: decisions name unknown block ids {unknown}")
            if missing := [block["id"] for block in blocks if block["id"] not in decisions_by_id]:
                raise RuntimeError(f"Page {page}: blocks {missing} have no decision")
            kept = []
            removed = []
            position = 0
            for block in blocks:
                decision = decisions_by_id[block["id"]]
                if decision["action"] not in ("keep", "drop", "flag"):
                    raise RuntimeError(f"Page {page}: block {block['id']} has unknown action {decision['action']!r}")
                strings = [
                    " ".join(string.split())
                    for string in [block["text"], *block["items"], *block["header"], *(c for row in block["rows"] for c in row)]
                ]
                if decision["action"] == "drop":
                    removed.append({"kind": decision["reason"], "value": "\n".join(strings)})
                    continue
                for string in strings:
                    found = source.find(string, position)
                    if found < 0 and string in source:
                        raise RuntimeError(f"Page {page}: block {block['id']} is out of source order: {string!r}")
                    if found < 0:
                        raise RuntimeError(f"Page {page}: block {block['id']} text is not in the OCR text: {string!r}")
                    position = found + len(string)
                kept.append(
                    {
                        **block,
                        "review_needed": decision["action"] == "flag",
                        "review_reason": decision["reason"] if decision["action"] == "flag" else "",
                    }
                )
            markers = Counter(MARKER.findall(text))
            figures = Counter(block["image_id"] for block in kept if block["type"] == "figure")
            if markers != figures:
                raise RuntimeError(
                    f"Page {page}: figure markers {dict(markers)} do not match kept figure blocks {dict(figures)}"
                )
            item.metadata["remediation"] = {"blocks": kept, "removed_artifacts": removed}
            item.metadata["verified"] = {"corrections": []}
        return StepResult(status=StepStatus.SUCCESS, items=ctx.items)


register_step(ENGINE_NAME, BuildPageAgent)
