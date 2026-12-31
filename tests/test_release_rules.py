"""Release regressions for grading, family limits and health checks."""
from datetime import datetime, timezone, timedelta
from types import SimpleNamespace
from unittest.mock import patch

import pytest
from app.domain.assessment import answered, completion_result, deadline, apply_mark
from app.domain.learning import available_slot, DomainError
from app.main import engine

CHOICE = dict(type="mcq", options=["أ", "ب"], correct=0, points=2)


@pytest.mark.parametrize("count", [1, 30, 31, 100])
def test_all_questions_count_but_worksheets_have_no_grade(count):
    item = {"questions": [CHOICE] * count}
    checkpoint = {"answers": {str(i): int(i == count-1) for i in range(count)}}
    result = completion_result("quiz", item, checkpoint, 1, 10)
    assert (result["score"], result["max_score"]) == (2*(count-1), 2*count)
    sheet = completion_result("worksheet", item, checkpoint, 1, 10)
    assert sheet == {"kind": "participation", "mastery_assessed": False}


@pytest.mark.parametrize("value", [False, True, None, -1, 2, "0", 0.0, [], {}])
def test_invalid_choice_does_not_complete(value):
    with pytest.raises(DomainError) as error:
        completion_result("quiz", {"questions": [CHOICE]}, {"answers": {"0": value}}, 1, 7)
    assert error.value.status == 422


def test_expiration_and_manual_grading():
    item = {"questions": [CHOICE, CHOICE, {"type": "open", "points": 3}]}
    result = completion_result("quiz", item, {"answers": {"1": 0}}, 1, 50, expired=True)
    assert (result["score"], result["max_score"], result["ungraded"]) == (2, 4, 1)
    marked = apply_mark(result, item["questions"][2], 2, 2)
    assert (marked["score"], marked["max_score"], marked["ungraded"]) == (4, 7, 0)
    with pytest.raises(DomainError):
        apply_mark(marked, item["questions"][2], 2, 1)


@pytest.mark.parametrize("answer,valid", [([-6, 6], True), ([], False), ([7], False), ([True], False)])
def test_number_line(answer, valid):
    assert answered({"type": "line"}, 0, {"0": answer}) is valid


def test_correction_and_blank_cells():
    q = {**CHOICE, "type": "true_false", "correction": True}
    assert answered(q, 0, {"0": 0})
    assert not answered(q, 0, {"0": 1, "fix0": "  "})
    assert answered(q, 0, {"0": 1, "fix0": "التصحيح"})
    table = {"type": "table", "grid": [["عنوان", ""], ["", "٢"]]}
    cells = {"0-1": "٠", "1-0": " "}
    assert not answered(table, 1, {"1": cells})
    cells["1-0"] = "٣"
    assert answered(table, 1, {"1": cells})


@pytest.mark.parametrize("zone", [None, timezone.utc, timezone(timedelta(hours=2))])
def test_timer_across_midnight(zone):
    row = SimpleNamespace(started_at=datetime(2026, 12, 31, 23, 55, tzinfo=zone))
    assert deadline(row, {"questions": [CHOICE]}) is None
    assert deadline(row, {"questions": [CHOICE], "rules": {"minutes": 10}}) == datetime(
        2027, 1, 1, 0, 5, tzinfo=zone or timezone.utc)


def test_five_child_limit_and_reuse():
    assert available_slot({1, 2, 4, 5}) == 3
    with pytest.raises(DomainError) as error:
        available_slot(set(range(1, 6)))
    assert error.value.status == 409


def test_readiness_recovers_without_disclosing_database_errors(client):
    with patch.object(engine, "connect", side_effect=RuntimeError("private-test-marker")):
        assert client.get("/api/health").json()["success"] is True
        response = client.get("/api/db-health")
        assert response.status_code == 503
        assert response.json()["code"] == "unavailable"
        assert "private-test-marker" not in response.text
        assert response.headers["x-request-id"] == response.json()["request_id"]
    assert client.get("/api/db-health").json()["success"] is True
