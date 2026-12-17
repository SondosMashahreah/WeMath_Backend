"""Bounded, read-only retrieval of published worksheet material."""
import re

from fastapi import HTTPException
from sqlalchemy import select
from app.cms.models import Content, PublishedResource
from app.repositories.lesson_resources import for_lesson

MENTION = re.compile(r"ورق[ةه]\s*(?:ال)?عمل|اوراق\s*عمل|أوراق\s*عمل|worksheet|ورق[ةه]", re.I)


def clean(value, n):
    return value.strip()[:n] if isinstance(value, str) else ""


def worksheet_context(db, lesson_id, key=None):
    rows = db.scalars(
        select(PublishedResource)
        .join(Content, Content.id == PublishedResource.content_id)
        .where(PublishedResource.lesson_id == lesson_id,
               PublishedResource.resource_type == "worksheet",
               Content.status == "published", Content.module == "worksheet")
        .order_by(PublishedResource.content_id).limit(9)
    ).all()
    if key and key != "resource":
        if int(key) > 2147483647:
            raise HTTPException(404, "ورقة العمل غير منشورة لهذا الدرس")
        # A specified worksheet is resolved independently of the list limit.
        selected = db.scalar(
            select(PublishedResource).join(Content, Content.id == PublishedResource.content_id)
            .where(PublishedResource.lesson_id == lesson_id,
                   PublishedResource.resource_type == "worksheet",
                   PublishedResource.content_id == int(key),
                   Content.status == "published", Content.module == "worksheet")
        )
        if not selected:
            raise HTTPException(404, "ورقة العمل غير منشورة لهذا الدرس")
        items = [selected.payload]
    else:
        items = [row.payload for row in rows]
        if not items:
            resource = next((r for r in for_lesson(lesson_id) if r["id"] == "worksheet" and not r.get("demo")), None)
            if resource and (resource.get("text") or resource.get("url")):
                items = [{**resource, "title": resource.get("label")}]
        if key == "resource" and rows:
            raise HTTPException(404, "اختر ورقة عمل منشورة")
    if not items:
        return {"status": "not_published"}
    if len(items) > 1:
        return {"status": "choose_worksheet", "titles": [clean(item.get("title"), 180) for item in items[:8]], "more": len(items) > 8}
    item = items[0]
    questions = item.get("questions") or []
    projected = []
    # Never transmit answer indexes, explanations, identity or asset URLs.
    for index, question in enumerate(questions[:8], 1):
        if not isinstance(question, dict):
            continue
        prompt = clean(question.get("prompt"), 1000)
        if not prompt:
            continue
        options = question.get("options")
        projected.append({"number": index, "prompt": prompt,
                          "options": [clean(v, 160) for v in options[:6]] if isinstance(options, list) else [],
                          "has_image": bool(question.get("image_url"))})
    text = clean(item.get("text"), 4000)
    return {
        "status": "available" if text or projected else "attachment_only",
        "title": clean(item.get("title"), 180), "learning_goal": clean(item.get("learning_goal"), 500),
        "text": text, "questions": projected,
        "truncated": len(questions) > 8 or len(item.get("text") or "") > 4000,
        "has_attachments": bool(item.get("url") or item.get("attachments") or item.get("media")),
    }
