"""Stable HTTP contracts. Keep successful v1 payloads unwrapped."""
from pydantic import BaseModel


class ApiError(BaseModel):
    detail: str
    code: str
    request_id: str


class Health(BaseModel):
    success: bool


class Live(Health):
    message: str


class AccountView(BaseModel):
    id: int
    username: str
    full_name: str
    email: str | None
    is_active: bool
    roles: list[str]
    grade: int | None
    track: str | None
    school: str | None
    phone: str | None
    directorate: str | None
    identity_number: str | None


class Children(BaseModel):
    limit: int
    children: list[AccountView]
