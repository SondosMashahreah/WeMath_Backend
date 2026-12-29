"""Types and stable revision identifiers shared by activity readers and writers."""
from datetime import datetime
import hashlib
import json
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

UUID_PATTERN = r'^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$'
Activity = Literal['quiz','worksheet','film','activity','game','story_video']


def digest(value):
    return hashlib.sha256(json.dumps(value,sort_keys=True,ensure_ascii=False,separators=(',',':')).encode()).hexdigest()


class Strict(BaseModel):
    model_config = ConfigDict(extra='forbid')


class Start(Strict):
    lesson_id: str = Field(min_length=1,max_length=200)
    activity: Activity
    resource_key: str = Field(min_length=1,max_length=100)
    request_key: str = Field(pattern=UUID_PATTERN)
    restart: bool = False


class Save(Strict):
    version: int = Field(ge=1)
    request_key: str = Field(pattern=UUID_PATTERN)
    checkpoint: dict = Field(default_factory=dict)
    active_seconds: int = Field(ge=0,le=86400)
    hints_used: int = Field(ge=0,le=3)
    interactions: int = Field(ge=0,le=100000)
    complete: bool = False

    @field_validator('checkpoint')
    @classmethod
    def bounded(cls,value):
        def walk(v,depth=0):
            if depth>8: raise ValueError('نقطة الحفظ متداخلة أكثر من المسموح')
            if isinstance(v,dict):
                if (len(v)>100 and v is not value.get('answers')) or any(len(k)>150 or k in ('__proto__','constructor','prototype') for k in v): raise ValueError('حقول حفظ غير صالحة')
                for child in v.values():walk(child,depth+1)
            elif isinstance(v,list):
                if len(v)>1000:raise ValueError('قائمة الحفظ طويلة')
                for child in v:walk(child,depth+1)
            elif isinstance(v,str) and len(v)>4000:raise ValueError('نص الحفظ طويل')
        walk(value)
        try: encoded=json.dumps(value,allow_nan=False)
        except ValueError:raise ValueError('قيم حفظ غير صالحة') from None
        if len(encoded.encode())>4*1024*1024:raise ValueError('تجاوز حجم الإجابات ٤ ميغابايت')
        return value


class AttemptView(BaseModel):
    id: str
    lesson_id: str
    activity: str
    resource_key: str
    content_revision: str
    title: str
    status: str
    version: int
    checkpoint: dict
    active_seconds: int
    hints_used: int
    interactions: int
    result: dict | None
    last_write_key: str | None
    started_at: datetime
    updated_at: datetime
    completed_at: datetime | None
    server_now: datetime
    deadline: datetime | None
    percent: int = Field(ge=0, le=100)
    content_changed: bool | None = None
