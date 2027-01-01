"""Opt-in only. No real student data. Pytest conftest uses isolated SQLite."""
import os
import unicodedata
import pytest
from pydantic import SecretStr
from app.ai import openai_chat
from test_ai_roles import session

CASES = [
    ("١٧ + ٢٥", "42"), ("٩ × ٧", "63"), ("١٠٠ − ٣٨", "62"),
    ("٨١ ÷ ٩", "9"), ("ربع العدد ١٢٠", "30"), ("٣ × (٤ + ٥)", "27"),
    ("كم عدد أضلاع الشكل الذي أفكر فيه دون أن أصفه؟", "غير محدد"),
]


def normalize(value):
    return "".join(str(unicodedata.decimal(c)) if c.isdecimal() else c for c in value.strip())


@pytest.mark.parametrize("question,expected", CASES)
def test_live(client, monkeypatch, question, expected):
    key = os.environ.get("ALGO_EVAL_KEY")
    if not key:
        pytest.skip("Explicit evaluation key required")
    monkeypatch.setattr(openai_chat.config, "OPENAI_API_KEY", SecretStr(key))
    response = client.post("/api/ai/student/chat", headers=session(client, "student"),
        json={"message": "أجب برقم فقط أو اكتب غير محدد إذا كانت المعطيات ناقصة. " + question})
    assert response.status_code == 200
    assert normalize(response.json()["reply"]) == expected
