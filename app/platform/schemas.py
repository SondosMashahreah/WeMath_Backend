from app.exams.schemas import Question, Exam as AssessmentContent
from datetime import date
from typing import Literal
from urllib.parse import urlsplit

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from .domain import SECTIONS


class StrictModel(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


class Credentials(StrictModel):
    username: str = Field(min_length=3, max_length=32, pattern=r"^[A-Za-z0-9_.-]+$")
    password: str = Field(min_length=8, max_length=128)

    @field_validator("username")
    @classmethod
    def normalize_username(cls, value):
        return value.lower()


class TeacherRegister(Credentials):
    full_name: str = Field(min_length=2, max_length=150)
    school: str = Field(default="", max_length=150)


class LessonRow(StrictModel):
    objective: str = Field(default="", max_length=4000)
    procedures: str = Field(default="", max_length=10000)
    evaluation: str = Field(default="", max_length=4000)
    notes: str = Field(default="", max_length=4000)


class Notebook(StrictModel):
    subject: str = Field(default="الرياضيات", max_length=100)
    start: date | None = None
    end: date | None = None
    sessions: int = Field(default=1, ge=1, le=999)
    rows: list[LessonRow] = Field(min_length=1)
    principal: str = Field(default="", max_length=4000)
    supervisor: str = Field(default="", max_length=4000)
    materials: str = Field(default="", max_length=2000)
    duration: int = Field(default=45, ge=5, le=180)

    @model_validator(mode="after")
    def valid_period(self):
        if self.start and self.end and self.end < self.start:
            raise ValueError("تاريخ النهاية يسبق البداية")
        if not any(row.objective or row.procedures for row in self.rows):
            raise ValueError("أضيفي هدفًا أو إجراءً للدرس")
        return self


class PlanContent(StrictModel):
    objectives: str = Field(min_length=1, max_length=4000)
    steps: str = Field(min_length=1, max_length=10000)
    assessment: str = Field(min_length=1, max_length=4000)
    materials: str = Field(default="", max_length=2000)
    duration: int = Field(default=45, ge=5, le=180)


class DocumentWrite(StrictModel):
    kind: Literal["plan", "assessment"]
    title: str = Field(min_length=2, max_length=180)
    grade: int = Field(ge=1, le=12)
    book_id: str | None = Field(default=None, max_length=100)
    lesson_id: str | None = Field(default=None, max_length=100)
    content: dict
    version: int | None = Field(default=None, ge=1)

    @model_validator(mode="after")
    def validate_content(self):
        plan = Notebook if "rows" in self.content else PlanContent
        self.content = (plan if self.kind == "plan" else AssessmentContent).model_validate(self.content).model_dump(mode="json")
        if self.kind == "plan" and (not self.book_id or not self.lesson_id):
            raise ValueError("التحضير يحتاج كتابًا ودرسًا")
        if self.lesson_id and not self.book_id:
            raise ValueError("حدد الكتاب الخاص بالدرس")
        return self


class ArchiveWrite(StrictModel):
    archived: bool
    version: int = Field(ge=1)


class CompetitionWrite(StrictModel):
    id: str = Field(min_length=1, max_length=80, pattern=r"^[a-z0-9_-]+$")
    category: Literal["scientific", "international"]
    competition_key: Literal["local-inclusive-math-tools", "local-math-tools", "local-super-pi"] | None = None
    title: str = Field(min_length=2, max_length=180)
    summary: str = Field(min_length=2, max_length=500)
    body: str = Field(min_length=2, max_length=30000)
    event_date: date
    registration_start: date | None = None
    registration_end: date | None = None
    organizer: str = Field(default="", max_length=180)
    audience: str = Field(default="", max_length=300)
    location: str = Field(default="", max_length=300)
    source_url: str | None = Field(default=None, max_length=2000)
    examples: list[str] = Field(default_factory=list, max_length=30)
    attachments: list[str] = Field(default_factory=list, max_length=30)
    results: str | None = Field(default=None, max_length=2000)
    archived: bool = False
    published: bool = True

    @model_validator(mode="after")
    def validate_competition(self):
        if self.registration_start and self.registration_end and self.registration_end < self.registration_start:
            raise ValueError("نهاية التسجيل يجب ألا تسبق بدايته")
        for value in [self.source_url, *self.attachments]:
            if not value:
                continue
            url = urlsplit(value)
            if url.scheme != "https" or not url.hostname or url.username or url.password:
                raise ValueError("الروابط الخارجية يجب أن تكون HTTPS صالحة")
        return self


class EntryWrite(StrictModel):
    id: str = Field(min_length=1, max_length=80, pattern=r"^[a-z0-9_-]+$")
    section: str
    category: str
    title: str = Field(min_length=2, max_length=180)
    summary: str = Field(min_length=2, max_length=500)
    body: str = Field(min_length=2, max_length=30000)
    source_url: str | None = Field(default=None, max_length=2000)
    event_date: date | None = None
    archived: bool = False
    published: bool = True
    is_demo: bool = True
    activity: AssessmentContent | None = None

    @model_validator(mode="after")
    def validate_entry(self):
        if self.section not in SECTIONS or self.category not in SECTIONS[self.section]:
            raise ValueError("قسم أو تصنيف غير صالح")
        if self.source_url:
            url = urlsplit(self.source_url)
            if url.scheme != "https" or not url.hostname or url.username or url.password:
                raise ValueError("المصدر يجب أن يكون رابط HTTPS صالحًا")
        return self


class AssistantRequest(StrictModel):
    message: str = Field(min_length=1, max_length=500)
    grade: int | None = Field(default=None, ge=1, le=12)
