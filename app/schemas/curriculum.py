from datetime import date
from pydantic import BaseModel


class Lesson(BaseModel):
    id: str
    position: int
    title: str


class Unit(Lesson):
    number_in_book: int
    lessons: list[Lesson]


class BookSummary(BaseModel):
    id: str
    grade: int
    semester: int | None
    period_label: str
    classification_label: str | None
    title: str
    source_url: str
    catalog_urls: list
    source_sha256: str
    snapshot_date: date


class Book(BookSummary):
    units: list[Unit]


class Catalog(BaseModel):
    books: list[Book]


class Books(BaseModel):
    books: list[BookSummary]


class Grades(BaseModel):
    grades: list[int]
