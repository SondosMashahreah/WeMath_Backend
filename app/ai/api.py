
import httpx

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, ConfigDict, Field
from typing import Literal

from app.core.config import settings

import logging

logger = logging.getLogger(__name__)


router = APIRouter(
    prefix="/api/ai",
    tags=["WeMath AI"],
)


class ChatTurn(BaseModel):
    model_config = ConfigDict(
        extra="forbid",
        str_strip_whitespace=True,
    )

    role: Literal["user", "assistant"]
    content: str = Field(
        min_length=1,
        max_length=1500,
    )


class AIChatRequest(BaseModel):
    model_config = ConfigDict(
        extra="forbid",
        str_strip_whitespace=True,
    )

    message: str = Field(
        min_length=1,
        max_length=2000,
    )

    history: list[ChatTurn] = Field(
        default_factory=list,
        max_length=10,
    )


@router.post("/chat")
async def chat_with_ai(data: AIChatRequest):

    if not settings.N8N_WEBHOOK_URL:
        raise HTTPException(
            status_code=503,
            detail="AI service is not configured",
        )

    if not settings.N8N_WEBHOOK_SECRET:
        raise HTTPException(
            status_code=503,
            detail="AI service is not configured",
        )

    payload = {
        "message": data.message,
        "history": [
            item.model_dump()
            for item in data.history
        ],
    }

    headers = {
        "X-WeMath-Secret": settings.N8N_WEBHOOK_SECRET,
    }

    try:
        async with httpx.AsyncClient(
            timeout=httpx.Timeout(60.0, connect=10.0)
        ) as client:

            response = await client.post(
                settings.N8N_WEBHOOK_URL,
                json=payload,
                headers=headers,
            )

            response.raise_for_status()

    except httpx.TimeoutException as exc:
        logger.error(
            "n8n webhook timeout: %s",
            str(exc),
        )

        raise HTTPException(
            status_code=504,
            detail="AI service timed out",
        ) from None

    except httpx.HTTPStatusError as exc:
        logger.error(
            "n8n returned HTTP %s: %s",
            exc.response.status_code,
            exc.response.text[:1000],
        )

        raise HTTPException(
            status_code=502,
            detail="AI service returned an HTTP error",
        ) from None

    except httpx.RequestError as exc:
        logger.error(
            "Could not connect to n8n: %s",
            repr(exc),
        )

        raise HTTPException(
            status_code=502,
            detail="Could not connect to AI service",
        ) from None

    try:
        result = response.json()
    except ValueError:
        raise HTTPException(
            status_code=502,
            detail="Invalid AI service response",
        ) from None

    reply = result.get("reply")

    if not isinstance(reply, str) or not reply.strip():
        raise HTTPException(
            status_code=502,
            detail="AI service returned an invalid response",
        )

    response_data = {
        "reply": reply.strip(),
    }

    # اختياري: إذا أرجع n8n الحقل verdict ("yes" | "no") نمرّره للواجهة
    # لتحريك Algo بدقة بدل الاعتماد على تحليل نص الرد.
    verdict = result.get("verdict")

    if verdict in ("yes", "no"):
        response_data["verdict"] = verdict

    return response_data
