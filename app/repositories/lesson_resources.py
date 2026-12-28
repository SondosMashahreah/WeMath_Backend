"""Supplemental content is editable separately from the official catalog."""
import json
from functools import lru_cache
from pathlib import Path
from app.cms.catalog import RESOURCE_LABELS
from urllib.parse import urlparse

RESOURCE_FILE = Path(__file__).resolve().parents[1] / "data" / "lesson_resources.json"


def defaults():
    return [
        {"id": "quiz", "label": RESOURCE_LABELS["quiz"], "demo": True, "text": "لم تُنشر مادة لهذا القسم بعد."},
        {"id": "worksheet", "label": RESOURCE_LABELS["worksheet"], "demo": True, "text": "لم تُنشر مادة لهذا القسم بعد."},
        {"id": "class_activity", "label": RESOURCE_LABELS["class_activity"], "demo": True, "text": "لم تُنشر مادة لهذا القسم بعد."},
        {"id": "film", "label": RESOURCE_LABELS["film"], "demo": True, "url": None, "text": "لم تُنشر مادة لهذا القسم بعد."},
        {"id": "activity", "label": RESOURCE_LABELS["activity"], "demo": True, "text": "لم تُنشر مادة لهذا القسم بعد."},
        {"id": "game", "label": RESOURCE_LABELS["game"], "demo": True, "text": "لم تُنشر مادة لهذا القسم بعد."},
        {"id": "story_video", "label": RESOURCE_LABELS["story_video"], "demo": True, "url": None, "text": "لم تُنشر مادة لهذا القسم بعد."},
    ]


@lru_cache(maxsize=1)
def overrides():
    return json.loads(RESOURCE_FILE.read_text(encoding="utf-8"))


def for_lesson(lesson_id: str):
    result = defaults()
    custom = overrides().get(lesson_id, {})
    for resource in result:
        replacement = custom.get(resource["id"], {})
        resource.update({k: v for k, v in replacement.items() if k in resource and k != "id"})
        if resource["id"] in {"film", "story_video"} and resource.get("url") and urlparse(resource["url"]).scheme != "https":
            resource["url"] = None
    return result
