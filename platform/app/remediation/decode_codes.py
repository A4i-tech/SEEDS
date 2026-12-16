from __future__ import annotations

import io

import zxingcpp
from omni_ingest.core.model import ResolvedResource, Step, StepResult, StepStatus
from omni_ingest.core.pipeline import IngestionContext, register_step
from PIL import Image

ENGINE_NAME = "decode_codes"


class DecodeCodesAgent(Step):
    async def run(self, ctx: IngestionContext[ResolvedResource]) -> StepResult:
        for item in ctx.items:
            if item.metadata.get("kind") != "image":
                continue
            lines = []
            for code in zxingcpp.read_barcodes(Image.open(io.BytesIO(await item.content.read(ctx)))):
                if code.format == zxingcpp.BarcodeFormat.QRCode:
                    kind = "QR code"
                elif code.format == zxingcpp.BarcodeFormat.EAN13 and code.text.startswith(("978", "979")):
                    kind = "ISBN"
                else:
                    kind = code.format.name
                lines.append(f"{kind}: {code.text}")
            if lines:
                item.metadata["accessibility"] = {"alt_text": "\n".join(lines), "review_needed": False, "review_reason": ""}
        return StepResult(status=StepStatus.SUCCESS, items=ctx.items)


register_step(ENGINE_NAME, DecodeCodesAgent)
