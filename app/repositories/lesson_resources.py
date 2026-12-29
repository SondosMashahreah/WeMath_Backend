"""Supplemental content is editable separately from the official catalog."""
import json
from functools import lru_cache
from pathlib import Path
from app.cms.catalog import RESOURCE_LABELS
from urllib.parse import urlparse

RESOURCE_FILE = Path(__file__).resolve().parents[1] / "data" / "lesson_resources.json"


def defaults():
    """Empty slots retain the legacy demo flag for older clients."""
    slots = []
    for kind in ("quiz", "worksheet", "class_activity", "film", "activity", "game", "story_video"):
        slot = {"id": kind, "label": RESOURCE_LABELS[kind], "demo": True,
                "text": "لم تُنشر مادة لهذا القسم بعد."}
        if kind in ("film", "story_video"):
            slot["url"] = None
        slots.append(slot)
    return slots


@lru_cache(maxsize=1)
def overrides():
    return json.loads(RESOURCE_FILE.read_text(encoding="utf-8"))


def for_lesson(lesson_id: str):
    result = defaults()
    custom = overrides().get(lesson_id, {})
    for resource in result:
        replacement = custom.get(resource["id"], {})
        if replacement.get("demo") is not False:
            continue
        resource.update({k: v for k, v in replacement.items() if k in resource and k != "id"})
        if resource["id"] in {"film", "story_video"} and resource.get("url") and urlparse(resource["url"]).scheme != "https":
            resource["url"] = None
    return result
