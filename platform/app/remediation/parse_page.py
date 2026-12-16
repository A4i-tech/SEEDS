from __future__ import annotations

import re

from omni_ingest.core.model import ResolvedResource, Step, StepResult, StepStatus
from omni_ingest.core.pipeline import IngestionContext, register_step
from pydantic import BaseModel

ENGINE_NAME = "parse_page"

HEADING = re.compile(r"(#{1,6})\s+(.+)")
MARKER = re.compile(r'<image id="([^"]+)"\s*/>')
LIST_LINE = re.compile(r"(?:[-*+•]|\d+[.)])\s+\S")
SEPARATOR_CELL = re.compile(r":?-+:?")


class ParsePageAgent(BaseModel, Step):
    async def run(self, ctx: IngestionContext[ResolvedResource]) -> StepResult:
        for item in ctx.items:
            if item.metadata.get("kind") in ("image", "page_image"):
                continue
            groups = []
            fresh = True
            for line in map(str.strip, (await item.content.decode(ctx)).splitlines()):
                if not line:
                    fresh = True
                elif HEADING.fullmatch(line) or MARKER.fullmatch(line):
                    groups.append([line])
                    fresh = True
                else:
                    if fresh:
                        groups.append([])
                    groups[-1].append(line)
                    fresh = False
            blocks = []
            for lines in groups:
                block = {
                    "id": f"b{len(blocks) + 1}",
                    "type": "paragraph",
                    "level": 0,
                    "text": "\n".join(lines),
                    "items": [],
                    "header": [],
                    "rows": [],
                    "image_id": "",
                }
                if heading := HEADING.fullmatch(lines[0]):
                    block.update(type="heading", level=len(heading[1]), text=heading[2])
                elif marker := MARKER.fullmatch(lines[0]):
                    block.update(type="figure", text="", image_id=marker[1])
                elif all(line.startswith("|") for line in lines):
                    cells = [[cell.strip() for cell in line.strip("|").split("|")] for line in lines]
                    separator = [row for row in cells[1:2] if all(SEPARATOR_CELL.fullmatch(cell) for cell in row)]
                    block.update(type="table", text="", header=cells[0], rows=cells[1 + len(separator) :])
                elif all(LIST_LINE.match(line) for line in lines):
                    block.update(type="list", text="", items=lines)
                blocks.append(block)
            item.metadata["blocks"] = blocks
        return StepResult(status=StepStatus.SUCCESS, items=ctx.items)


register_step(ENGINE_NAME, ParsePageAgent)
