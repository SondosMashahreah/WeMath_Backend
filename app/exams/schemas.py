"""Shared question contract for draft editors, publication and reusable banks."""
from typing import Literal
from urllib.parse import urlsplit
from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator


class Strict(BaseModel):
    model_config = ConfigDict(extra='forbid', str_strip_whitespace=True)


class DraftQuestion(Strict):
    type: Literal['mcq', 'true_false', 'numeric', 'written', 'table', 'line'] = 'mcq'
    prompt: str = Field(default='', max_length=1500)
    options: list[str] = Field(max_length=6)
    correct: int = Field(default=-1, ge=-1, le=5)
    explanation: str = Field(default='', max_length=2000)
    image_url: str = Field(default='', max_length=2000)
    image_alt: str = Field(default='', max_length=300)
    points: int = Field(default=1, ge=1, le=100)

    line_start: int = Field(default=-6, ge=-1000, le=1000)
    line_end: int = Field(default=6, ge=-1000, le=1000)
    section: str = Field(default='', max_length=1500)
    drawing: str = Field(default='', max_length=240050, pattern=r'^$|^data:image/(png|jpeg);base64,[A-Za-z0-9+/]+=*$')
    grid: list[list[str]] = Field(default_factory=list, max_length=30)
    correction: bool = False
    solution: str = Field(default='', max_length=1500)

    @model_validator(mode='after')
    def structure(self):
        if self.type=='line' and not 1 <= self.line_end - self.line_start <= 40:
            raise ValueError('راجعي حدود خط الأعداد، حتى 41 نقطة')
        if sum(len(row) for row in self.grid)>100 or any(len(row)>15 or any(len(cell)>300 for cell in row) for row in self.grid):
            raise ValueError('الجدول كبير جدًا')
        if self.type in ('true_false','mcq'):
            if len(self.options)<2:
                raise ValueError('أضيفي خيارين على الأقل')
        elif self.options or self.correct != -1:
            raise ValueError('السؤال الكتابي لا يستخدم خيارات')
        return self

    @field_validator('image_url')
    @classmethod
    def image_link(cls, value):
        if value:
            url = urlsplit(value)
            if url.scheme != 'https' or not url.hostname or url.username or url.password:
                raise ValueError('صورة السؤال تحتاج رابط HTTPS صالحًا دون بيانات دخول')
        return value

    @field_validator('options')
    @classmethod
    def bound_options(cls, value):
        if any(len(option) > 500 for option in value):
            raise ValueError('كل خيار بحد أقصى 500 حرف')
        return value


class Question(DraftQuestion):
    prompt: str = Field(min_length=1, max_length=1500)


    @model_validator(mode='after')
    def complete(self):
        if self.image_url and not self.image_alt:
            raise ValueError('أضف وصفًا للصورة لتسهيل الوصول')
        if self.type not in ('true_false','mcq'):
            if self.type == 'table' and not any(not cell for row in self.grid for cell in row):
                raise ValueError('اترك خانة فارغة للإجابة في الجدول')
            return self
        if self.correct < 0:
            raise ValueError('حددي الإجابة الصحيحة قبل النشر')
        self.options = [value.strip() for value in self.options]
        if any(not value for value in self.options) or len(set(self.options)) != len(self.options) or self.correct >= len(self.options):
            raise ValueError('أدخل خيارات مختلفة وحدد الإجابة الصحيحة')
        if self.type == 'true_false' and self.options != ['صح', 'خطأ']:
            raise ValueError('خيارات صح أو خطأ يجب أن تكون: صح، خطأ')
        return self


class Exam(Strict):
    instructions: str = Field(default='', max_length=30000)
    questions: list[Question] = Field(min_length=1, max_length=30)
