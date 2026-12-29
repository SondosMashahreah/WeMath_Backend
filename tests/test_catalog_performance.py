from sqlalchemy import event

from app.api.curriculum import catalog_cache


def test_catalog_query_budget_and_encoding(client):
    engine = client.db_sessions.kw["bind"]
    statements = []

    @event.listens_for(engine, "before_cursor_execute")
    def record(conn, cursor, statement, params, context, many):
        if statement.lstrip().upper().startswith("SELECT"):
            statements.append(statement)

    path = "/api/curriculum/catalog"
    raw = client.get(path, headers={"Accept-Encoding": "gzip;q=0"})
    assert raw.status_code == 200 and raw.json()["books"]
    assert len(statements) == 3
    assert "content-encoding" not in raw.headers
    zipped = client.get(path, headers={"Accept-Encoding": "gzip"})
    assert zipped.headers["content-encoding"] == "gzip"
    assert zipped.json() == raw.json()
    assert len(statements) == 3
    assert "Accept-Encoding" in zipped.headers["vary"]
    assert client.get(path, headers={"Authorization": "Bearer test"}).headers["cache-control"] == "no-store"
    catalog_cache.expires = 0
    assert client.get(path).json() == raw.json()
    assert len(statements) == 6


def test_overview_budget(client):
    from app.cms.management import overview
    from app.models import User
    from sqlalchemy import select, func

    with client.db_sessions() as db:
        total = db.scalar(select(func.count()).select_from(User))
        active = db.scalar(select(func.count()).select_from(User).where(User.is_active))
        queries = []

        @event.listens_for(db.get_bind(), "before_cursor_execute")
        def record(conn, cursor, statement, params, context, many):
            queries.append(statement)

        result = overview(days=7, db=db)
        assert (result["users"], result["enabled"]) == (total, active)
        assert len(result["series"]) == 7
        assert len(queries) == 5


def test_index_review_skips_existing_leading_column(client):
    from scripts.performance_indexes import missing
    from sqlalchemy import inspect, text

    engine = client.db_sessions.kw["bind"]
    with engine.begin() as conn:
        conn.execute(text("CREATE INDEX test_signup ON users (created_at, id)"))
        candidates = list(missing(inspect(conn)))
        assert ("users", "created_at") not in candidates
        assert ("activity_attempts", "updated_at") in candidates
