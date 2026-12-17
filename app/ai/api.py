
import httpx

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, ConfigDict, Field
from typing import Literal

from app.core.config import settings
from app.auth.dependencies import require_roles
from app.platform.auth import teacher_required
from app.ai.roles import AgentRole, agent_prompt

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


async def forward_chat(data: AIChatRequest, role: AgentRole):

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
        "agent_role": role,
        "system_prompt": agent_prompt(role),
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
        logger.error("n8n returned HTTP %s", exc.response.status_code)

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

    if not isinstance(result, dict):
        raise HTTPException(status_code=502, detail="Invalid AI service response")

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


@router.post("/chat")
async def chat_with_ai(data: AIChatRequest):
    # Public endpoint deliberately never accepts an authenticated agent role.
    return await forward_chat(data, "visitor")


@router.post("/student/chat", dependencies=[Depends(require_roles("student"))])
async def student_chat(data: AIChatRequest):
    return await forward_chat(data, "student")


@router.post("/parent/chat", dependencies=[Depends(require_roles("parent"))])
async def parent_chat(data: AIChatRequest):
    return await forward_chat(data, "parent")


@router.post("/teacher/chat", dependencies=[Depends(teacher_required)])
async def teacher_chat(data: AIChatRequest):
    return await forward_chat(data, "teacher")
