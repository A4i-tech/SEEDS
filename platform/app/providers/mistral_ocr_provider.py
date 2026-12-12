from __future__ import annotations

import base64

from mistralai.azure.client import MistralAzure
from mistralai.azure.client import models as azure_models

from app.platform.settings import get_settings


class MistralOcrProvider:
    async def ocr_image(self, data: bytes, content_type: str) -> str:
        settings = get_settings()

        uri = f"data:{content_type};base64,{base64.b64encode(data).decode()}"
        document = azure_models.ImageURLChunk(image_url=uri)

        async with MistralAzure(
            api_key=settings.mistral_ocr_api_key, server_url=settings.mistral_ocr_endpoint
        ) as client:
            result = await client.ocr.process_async(model=settings.mistral_ocr_model, document=document)

        if not result.pages:
            raise RuntimeError("Mistral OCR returned no pages")

        return "\n\n".join(page.markdown for page in result.pages)


_provider = MistralOcrProvider()


def get_mistral_ocr_provider() -> MistralOcrProvider:
    return _provider
