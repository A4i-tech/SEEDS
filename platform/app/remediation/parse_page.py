from __future__ import annotations

import re

from omni_ingest.core.model import ResolvedResource, Step, StepResult, StepStatus
from omni_ingest.core.pipeline import IngestionContext, register_step
from pydantic import BaseModel

ENGINE_NAME = "parse_page"

HEADING = re.compile(r"(#{1,6})\s+(.+)")
MARKER = re.compile(r'<image id="([^"]+)"\s*/>')
LIST_LINE = re.compile(r"(?:[-*+•]|\(?\w{1,3}[.)])\s+\S")


class ParsePageAgent(BaseModel, Step):
    async def run(self, ctx: IngestionContext[ResolvedResource]) -> StepResult:
        for item in ctx.items:
            if item.metadata.get("kind") in ("image", "page_image"):
                continue
            blocks = []
            for chunk in re.split(r"\n\s*\n", await item.content.decode(ctx)):
                chunk = chunk.strip()
                if not chunk:
                    continue
                lines = [line.strip() for line in chunk.splitlines()]
                block = {
                    "id": f"b{len(blocks) + 1}",
                    "type": "paragraph",
                    "level": 0,
                    "text": chunk,
                    "items": [],
                    "header": [],
                    "rows": [],
                    "image_id": "",
                }
                if HEADING.fullmatch(chunk):
                    level, text = HEADING.fullmatch(chunk).groups()
                    block.update(type="heading", level=len(level), text=text)
                elif MARKER.fullmatch(chunk):
                    block.update(type="figure", text="", image_id=MARKER.fullmatch(chunk).group(1))
                elif all(line.startswith("|") for line in lines):
                    cells = [[cell.strip() for cell in line.strip("|").split("|")] for line in lines]
                    block.update(type="table", text="", header=cells[0], rows=cells[2:])
                elif all(LIST_LINE.match(line) for line in lines):
                    block.update(type="list", text="", items=lines)
                blocks.append(block)
            item.metadata["blocks"] = blocks
        return StepResult(status=StepStatus.SUCCESS, items=ctx.items)


register_step(ENGINE_NAME, ParsePageAgent)
