import ast
import sys
from pathlib import Path

import pytest

from app.domain.assessment import apply_mark, completion_result
from app.domain.learning import DomainError
from app.repositories import lesson_resources


def test_grading_is_independent_of_http_and_storage():
    source = Path(__file__).parents[1] / "app/domain/assessment.py"
    allowed = sys.stdlib_module_names
    for node in ast.walk(ast.parse(source.read_text(encoding="utf-8"))):
        if isinstance(node, ast.ImportFrom):
            modules = [node.module or ""]
        elif isinstance(node, ast.Import):
            modules = [alias.name for alias in node.names]
        else:
            continue
        for module in modules:
            assert module.partition(".")[0] in allowed or module.startswith("app.domain.")


def test_manual_mark_once_and_no_worksheet_score():
    question = {"type": "open", "points": 3}
    item = {"questions": [question]}
    answers = {"answers": {"0": "حل"}}
    worksheet = completion_result("worksheet", item, answers, 1, 10)
    assert "score" not in worksheet
    with pytest.raises(DomainError):
        apply_mark(worksheet, question, 0, 1)
    quiz = completion_result("quiz", item, answers, 1, 10)
    marked = apply_mark(quiz, question, 0, 2)
    assert marked["score"] == 2 and marked["max_score"] == 3
    assert quiz["ungraded"] == 1 and marked["ungraded"] == 0
    with pytest.raises(DomainError):
        apply_mark(marked, question, 0, 2)


def test_legacy_resources_require_explicit_publication(monkeypatch):
    monkeypatch.setattr(lesson_resources, "overrides", lambda: {"lesson": {
        "film": {"demo": True, "url": "https://example.com/demo"},
        "quiz": {"text": "sample"},
        "worksheet": {"demo": False, "text": "published"},
    }})
    slots = {r["id"]: r for r in lesson_resources.for_lesson("lesson")}
    assert slots["film"]["url"] is None
    assert slots["quiz"]["text"] != "sample"
    assert slots["worksheet"]["text"] == "published"
