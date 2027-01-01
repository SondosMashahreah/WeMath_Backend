
from app.core.observability import outgoing
from urllib.parse import urlsplit
import re
import httpx

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, ConfigDict, Field
from typing import Literal

from app.core.config import settings
from app.auth.dependencies import require_roles
from app.platform.auth import teacher_required, bearer
from app.auth.portal import owner
from app.ai.exam import exam_reply
from app.ai import openai_chat
from app.ai.roles import AgentRole, agent_prompt
from app.ai.context import resolve_context, prompt_with_context, segments
from app.ai.worksheet import worksheet_context
from app.ai.progress import private_progress_response, provider_history
from app.ai.navigation import named_navigation_response
from app.ai.resources import allowed_kinds, requested_kind, lesson_scope, resource_context, inventory, INVENTORY
from app.db.database import get_db
from app.models.user import User
from sqlalchemy.orm import Session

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

    context_path: str | None = Field(default=None, max_length=600)

    resource_key: str | None = Field(default=None, pattern=r"^(?:resource|(?:teacher-game-)?[1-9][0-9]{0,9})$", max_length=23)

    history: list[ChatTurn] = Field(
        default_factory=list,
        max_length=10,
    )


async def forward_chat(data: AIChatRequest, role: AgentRole, db: Session, context: dict | None = None):
    # Strip contact details before passing free text to either external provider.
    def minimise(text):
        text = re.sub(r"[^\s@]+@[^\s@]+\.[^\s@]+", "[بريد محجوب]", text)
        return re.sub(r"(?<!\d)(?:\+?970|\+?972|0|٠|۰)[5٥۵]\d{8}(?!\d)|(?i:رقم الهوية|هوية|identity|id)\s*[:#-]?\s*\d{8,12}(?!\d)", "[بيانات محجوبة]", text)

    data = data.model_copy(update={
        "message": minimise(data.message),
        "history": [turn.model_copy(update={"content": minimise(turn.content)}) for turn in data.history],
    })
    if openai_chat.configured():
        return await openai_chat.answer(
            db, prompt_with_context(agent_prompt(role), context or {}),
            [turn.model_dump() for turn in provider_history(data.history, role)],
            data.message,
        )

    if not settings.N8N_WEBHOOK_URL:
        raise HTTPException(
            status_code=503,
            detail="AI service is not configured",
        )

    endpoint = urlsplit(settings.N8N_WEBHOOK_URL)
    if settings.production and (
        endpoint.scheme != "https" or not re.fullmatch(r"[a-z0-9-]+\.app\.n8n\.cloud", endpoint.netloc)
        or not endpoint.path.startswith("/webhook/")
    ):
        raise HTTPException(503, "راجعي إعدادات المساعد")
    if not settings.N8N_WEBHOOK_SECRET:
        raise HTTPException(
            status_code=503,
            detail="AI service is not configured",
        )

    payload = {
        "message": data.message,
        "agent_role": role,
        "system_prompt": prompt_with_context(agent_prompt(role), context or {}),
        "history": [
            item.model_dump()
            for item in provider_history(data.history, role)
        ],
    }

    headers = {
        "X-WeMath-Secret": settings.N8N_WEBHOOK_SECRET,
        **outgoing(),
    }

    try:
        async with httpx.AsyncClient(
            timeout=httpx.Timeout(60.0, connect=10.0), follow_redirects=False, trust_env=False
        ) as client:

            response = await client.post(
                settings.N8N_WEBHOOK_URL,
                json=payload,
                headers=headers,
            )

            response.raise_for_status()

    except httpx.TimeoutException:
        logger.error("n8n TimeoutException")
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

    except httpx.RequestError:
        logger.error("n8n RequestError")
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
async def chat_with_ai(data: AIChatRequest, db: Session = Depends(get_db), credentials=Depends(bearer)):
    if credentials:
        user = owner(credentials, db)
        if locked := exam_reply(db, user.id):
            return locked
    # Visitor requests never use private account or catalog context.
    return await forward_chat(data, "visitor", db, resolve_context("visitor", data.context_path))


def account_context(data, role, user, db):
    context = resolve_context(role, data.context_path, db, user.id)
    if "lesson" in context:
        lesson_id, active = lesson_scope(role, segments(data.context_path))
        if lesson_id:
            kind = active if active in allowed_kinds(role) else requested_kind(data.message)
            if kind is None and not INVENTORY.search(data.message):
                kind = next((k for turn in reversed(data.history[-4:]) if turn.role == "user"
                             and (k := requested_kind(turn.content))), None)
            if kind in allowed_kinds(role):
                key = data.resource_key if active == kind else None
                if kind == "worksheet" and role == "student" and not (key or "").startswith("teacher-game-"):
                    context["worksheet"] = worksheet_context(db, lesson_id, key)
                else:
                    context["resource"] = resource_context(db, role, lesson_id, kind, key, data.message)
            elif kind:
                context["resource"] = {"kind": kind, "status": "not_allowed"}
            elif INVENTORY.search(data.message):
                context["resources"] = inventory(db, role, lesson_id)
    # This is a read-only transaction; release the connection before external inference.
    db.rollback()
    return context


@router.get("/student/exam")
def exam_status(user: User = Depends(require_roles("student")), db: Session = Depends(get_db)):
    return exam_reply(db, user.id) or {"exam_locked": False}


@router.post("/student/chat")
async def student_chat(data: AIChatRequest, user: User = Depends(require_roles("student")), db: Session = Depends(get_db)):
    if locked := exam_reply(db, user.id):
        return locked
    navigation = named_navigation_response(db, "student", user, data)
    if navigation is not None:
        return navigation
    private = private_progress_response(db, "student", user, data)
    if private is not None:
        return private
    return await forward_chat(data, "student", db, account_context(data, "student", user, db))


@router.post("/parent/chat")
async def parent_chat(data: AIChatRequest, user: User = Depends(require_roles("parent")), db: Session = Depends(get_db)):
    if locked := exam_reply(db, user.id):
        return locked
    navigation = named_navigation_response(db, "parent", user, data)
    if navigation is not None:
        return navigation
    private = private_progress_response(db, "parent", user, data)
    if private is not None:
        return private
    return await forward_chat(data, "parent", db, account_context(data, "parent", user, db))


@router.post("/teacher/chat")
async def teacher_chat(data: AIChatRequest, user: User = Depends(teacher_required), db: Session = Depends(get_db)):
    if locked := exam_reply(db, user.id):
        return locked
    navigation = named_navigation_response(db, "teacher", user, data)
    if navigation is not None:
        return navigation
    return await forward_chat(data, "teacher", db, account_context(data, "teacher", user, db))
