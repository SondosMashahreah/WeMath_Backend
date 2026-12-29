"""Review PostgreSQL index candidates. Run with -m scripts.performance_indexes.
Only --apply creates missing indexes. Use on a direct connection during low load.
"""
import argparse
from sqlalchemy import inspect
from app.db.database import engine

CANDIDATES = (
    ("users", "created_at"),
    ("cms_audit", "created_at"),
    ("activity_attempts", "updated_at"),
    ("activity_attempts", "completed_at"),
)


def missing(inspector):
    for table, column in CANDIDATES:
        indexes = inspector.get_indexes(table)
        if not any(
            idx.get("column_names", [])[:1] == [column]
            and idx.get("dialect_options", {}).get("postgresql_where") is None
            for idx in indexes
        ):
            yield table, column


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--apply", action="store_true")
    args = parser.parse_args()
    if engine.dialect.name != "postgresql":
        parser.error("PostgreSQL only")
    with engine.connect().execution_options(isolation_level="AUTOCOMMIT") as conn:
        for table, column in missing(inspect(conn)):
            # Names come exclusively from CANDIDATES.
            name = f"ix_wm_perf_{table}_{column}"
            sql = f'CREATE INDEX CONCURRENTLY "{name}" ON "{table}" ("{column}")'
            print(sql)
            if args.apply:
                conn.exec_driver_sql(sql)


if __name__ == "__main__":
    main()
