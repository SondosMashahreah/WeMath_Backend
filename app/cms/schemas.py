from app.platform.schemas import Notebook
from app.games.schemas import DraftGame
from app.exams.schemas import DraftQuestion
from typing import Literal
from datetime import date
from urllib.parse import urlsplit
from pydantic import BaseModel, EmailStr, ConfigDict, Field, field_validator, model_validator
from app.schemas.auth import AccountCredentials
from .catalog import MODULES, TEAM_MODULES


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


TeamType = Literal["students", "teachers", "other"]


def validate_scope(kind, modules):
    if not set(modules).issubset(TEAM_MODULES[kind]):
        raise ValueError("اختاري أقسامًا متاحة لنوع الفريق فقط")


class WorkspaceWrite(Strict):
    @model_validator(mode="before")
    @classmethod
    def infer_old_client_scope(cls, data):
        if isinstance(data, dict) and "team_type" not in data and isinstance(data.get("modules"), list):
            if all(key in TEAM_MODULES["students"] for key in data["modules"]):
                return {**data, "team_type": "students"}
        return data

    @model_validator(mode="after")
    def scoped(self):
        validate_scope(self.team_type, self.modules)
        return self

    team_type: TeamType = "other"
    name: str = Field(min_length=2, max_length=150)
    modules: list[str] = Field(min_length=1, max_length=max(map(len, TEAM_MODULES.values())))
    member_ids: list[int] = Field(default_factory=list, max_length=500)
    can_publish: bool = False
    active: bool = True
    version: int | None = Field(default=None, ge=1)

    @field_validator("modules")
    @classmethod
    def valid_modules(cls, value):
        if len(set(value)) != len(value) or not set(value) <= MODULES.keys():
            raise ValueError("اختر أقسامًا صحيحة دون تكرار")
        return value


class StaffCreate(AccountCredentials):
    @model_validator(mode="after")
    def scoped(self):
        validate_scope(self.team_type, self.modules)
        return self

    email: EmailStr
    team_type: TeamType = "other"
    create_workspace: bool = False
    modules: list[str] = Field(default_factory=lambda data: list(TEAM_MODULES[data["team_type"]]), min_length=1, max_length=max(map(len, TEAM_MODULES.values())))

    @field_validator("modules")
    @classmethod
    def valid_modules(cls, value):
        if len(set(value)) != len(value) or not set(value) <= MODULES.keys():
            raise ValueError("أقسام غير صالحة")
        return value

    full_name: str = Field(min_length=2, max_length=150)


class StaffUpdate(Strict):
    is_active: bool
    password: str | None = Field(default=None, min_length=8, max_length=128)


class MediaReference(Strict):
    asset_id: str = Field(pattern=r"^[0-9a-f-]{36}$")
    kind: Literal["image", "video", "document", "html", "audio"]
    extension: Literal["", "pdf", "docx", "xlsx", "pptx"] = ""
    alt: str = Field(default="", max_length=300)
    caption: str = Field(default="", max_length=1000)


class LibraryMetadata(Strict):
    book: str = Field(default="", max_length=200)
    unit: str = Field(default="", max_length=200)
    lesson: str = Field(default="", max_length=200)
    page: int | None = Field(default=None, ge=1, le=9999)
    question: str = Field(default="", max_length=80)
    year: int | None = Field(default=None, ge=1900, le=2199)
    english: str = Field(default="", max_length=180)
    symbol: str = Field(default="", max_length=100)
    answer: str = Field(default="", max_length=15000)


class ExamRules(Strict):
    minutes: int | None = Field(None,ge=1,le=1440)
    attempts: int | None = Field(None,ge=1)
    shuffle_questions: bool = False
    shuffle_options: bool = False


class Payload(Strict):
    rules: ExamRules | None = None
    preparation: Notebook | None = None
    family_grade: int | None = Field(default=None, ge=1, le=12)
    week: list[str] = Field(default_factory=list, max_length=7)

    @field_validator("week")
    @classmethod
    def validate_days(cls, days):
        if any(len(day) > 1200 for day in days):
            raise ValueError("الحد الأقصى لليوم ١٢٠٠ حرف")
        return days

    library: LibraryMetadata | None = None
    word_sources: list[str] = Field(default_factory=list, max_length=30)
    competition_key: Literal["local-math-tools", "local-inclusive-math-tools", "local-super-pi"] | None = None
    lesson_audience: Literal["students", "teachers"] | None = None
    learning_goal: str = Field(default='', max_length=500)
    hints: list[str] = Field(default_factory=list, max_length=3)
    completion_message: str = Field(default='', max_length=500)

    @model_validator(mode='after')
    def hint_lengths(self):
        if any(len(hint)>500 for hint in self.hints): raise ValueError('التلميح أطول من 500 حرف')
        return self

    game: DraftGame | None = None
    media: list[MediaReference] = Field(default_factory=list, max_length=20)
    summary: str = Field(default="", max_length=500)
    body: str = Field(default="", max_length=30000)
    source_url: str = Field(default="", max_length=2000)
    lesson_id: str = Field(default="", max_length=200)
    category: str = Field(default="", max_length=32)
    event_date: date | None = None
    organizer: str = Field(default="", max_length=180)
    audience: str = Field(default="", max_length=300)
    location: str = Field(default="", max_length=300)
    registration_start: date | None = None
    registration_end: date | None = None
    attachments: list[str] = Field(default_factory=list, max_length=30)
    questions: list[DraftQuestion] = Field(default_factory=list)
    results: str = Field(default="", max_length=2000)
    examples: list[str] = Field(default_factory=list, max_length=30)

    @field_validator("event_date", "registration_start", "registration_end", mode="before")
    @classmethod
    def blank_date(cls, value):
        return value or None

    @model_validator(mode="after")
    def links_and_dates(self):
        for value in [self.source_url, *self.attachments, self.results]:
            if not value:
                continue
            link = urlsplit(value)
            if len(value) > 2000 or link.scheme != "https" or not link.hostname or link.username or link.password:
                raise ValueError("استخدم روابط HTTPS صالحة دون بيانات دخول")
        if self.registration_start and self.registration_end and self.registration_end < self.registration_start:
            raise ValueError("نهاية التسجيل تسبق بدايته")
        return self


class ContentWrite(Strict):
    workspace_id: int
    module: str
    title: str = Field(min_length=2, max_length=180)
    payload: Payload
    version: int | None = Field(default=None, ge=1)

    @model_validator(mode="after")
    def workshop_date_range(self):
        if self.module == "workshops" and self.payload.event_date and not 1900 <= self.payload.event_date.year <= 2199:
            raise ValueError("موعد الورشة يجب أن يكون بين 1900 و2199")
        return self

    @field_validator("module")
    @classmethod
    def valid_module(cls, value):
        if value not in MODULES:
            raise ValueError("قسم غير صالح")
        return value


class Transition(Strict):
    version: int = Field(ge=1)
    status: Literal["draft", "review", "published", "archived"]
