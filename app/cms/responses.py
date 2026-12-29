"""Read models keep ORM internals out of CMS responses."""
from datetime import datetime
from typing import Literal

from pydantic import BaseModel


class Acknowledged(BaseModel):
    ok: bool


class ContentView(BaseModel):
    id: int
    workspace_id: int
    module: str
    title: str
    payload: dict
    status: str
    version: int
    author_id: int
    updated_at: datetime


class ContentPage(BaseModel):
    items: list[ContentView]
    total: int
    counts: dict[str, int]


class ImportReceipt(BaseModel):
    created: int
    ids: list[int]


class AccountLabel(BaseModel):
    id: int
    name: str
    username: str
    active: bool


class Relation(AccountLabel):
    relation: Literal["parent", "child"]


class ManagedAccount(AccountLabel):
    roles: list[str]
    email: str | None
    family: list[Relation]
    version: int
    created: datetime


class AccountsPage(BaseModel):
    total: int
    roles: list[str]
    items: list[ManagedAccount]


class AccountClass(BaseModel):
    id: int
    name: str
    teacher: str
    archived: bool
    approved: bool | None


class DayCounts(BaseModel):
    day: str
    registrations: int
    actions: int


class Overview(BaseModel):
    users: int
    enabled: int
    links: int
    learners: int
    completed: int
    roles: dict[str, int]
    content: dict[str, int]
    media_bytes: int
    storage: str
    series: list[DayCounts]


class HistoryEntry(BaseModel):
    id: str
    title: str
    summary: str
    published: bool


class HistoryPage(BaseModel):
    items: list[HistoryEntry]
    total: int
