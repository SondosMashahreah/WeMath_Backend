"""Adopt runtime tables without resetting existing security, history or deadline rows."""
from alembic import op
import sqlalchemy as sa

revision = "wm_db_integrity_20261229"
down_revision = "wemath_coverage_20261228"
branch_labels = depends_on = None

# The names below belong exclusively to this revision. All DDL runs in one transaction.
RULES = (
    ("security_recovery", "fk_wm_recovery_user", "FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE"),
    ("cms_history_v1", "fk_wm_history_content", "FOREIGN KEY (content) REFERENCES cms_content(id)"),
    ("cms_history_v1", "fk_wm_history_actor", "FOREIGN KEY (actor) REFERENCES users(id)"),
    ("cms_history_v1", "fk_wm_history_publisher", "FOREIGN KEY (publisher) REFERENCES users(id)"),
    ("cms_attempt_deadlines", "fk_wm_deadline_attempt",
     "FOREIGN KEY (attempt) REFERENCES activity_attempts(id) ON DELETE CASCADE DEFERRABLE INITIALLY DEFERRED"),
    ("activity_attempts", "ck_wm_attempt_counts",
     "CHECK (version >= 1 AND active_seconds >= 0 AND hints_used >= 0 AND interactions >= 0)"),
    ("daily_attempts", "ck_wm_daily_points", "CHECK (earned >= 0 AND (choice IS NULL OR choice BETWEEN 0 AND 3))"),
    ("cms_content", "ck_wm_content_version", "CHECK (version > 0)"),
    ("cms_history_v1", "ck_wm_history_version", "CHECK (version > 0)"),
    ("security_windows", "ck_wm_window_hits", "CHECK (hits > 0)"),
)
INDEXES = (
    ("cms_memberships", "ix_wm_member_workspaces", "user_id, workspace_id"),
    ("cms_published_media", "ix_wm_media_content", "asset_id, content_id"),
    ("cms_content", "ix_wm_workspace_updated", "workspace_id, updated_at DESC, id DESC"),
    ("activity_attempts", "ix_wm_activity_latest",
     "student_id, lesson_id, activity, resource_key, started_at DESC, id DESC"),
    ("activity_attempts", "ix_wm_student_history", "student_id, started_at DESC, id DESC"),
    ("cms_audit", "ix_wm_audit_actor", "actor_id, created_at DESC"),
    ("studio_recipients", "ix_wm_learner_tasks", "learner, task"),
)


def upgrade():
    op.execute("SET LOCAL lock_timeout = '4s'")
    op.execute("SET LOCAL statement_timeout = '90s'")
    op.execute("""CREATE TABLE IF NOT EXISTS security_windows (
        key varchar(64) PRIMARY KEY, until integer NOT NULL, hits integer NOT NULL)""")
    op.execute("""CREATE TABLE IF NOT EXISTS security_recovery (
        user_id integer PRIMARY KEY, digest varchar(64) UNIQUE NOT NULL,
        until integer NOT NULL, version integer NOT NULL)""")
    op.execute("""CREATE TABLE IF NOT EXISTS cms_history_v1 (
        content integer NOT NULL, version integer NOT NULL, actor integer,
        action varchar, title varchar, data json, stamp timestamptz DEFAULT now(),
        due timestamptz, publisher integer, error varchar, PRIMARY KEY (content, version))""")
    op.execute("""CREATE TABLE IF NOT EXISTS cms_attempt_deadlines (
        attempt varchar(36) PRIMARY KEY, due timestamptz)""")
    db = sa.inspect(op.get_bind())
    for table, pk, cols in (
        ("security_windows", ["key"], "key until hits"),
        ("security_recovery", ["user_id"], "user_id digest until version"),
        ("cms_history_v1", ["content", "version"], "content version actor action title data stamp due publisher error"),
        ("cms_attempt_deadlines", ["attempt"], "attempt due"),
    ):
        fields = {col["name"]: col["type"] for col in db.get_columns(table)}
        if (db.get_pk_constraint(table)["constrained_columns"] != pk or
                not set(cols.split()) <= fields.keys() or
                any(not getattr(fields[k], "timezone", False) for k in ("due", "stamp") if k in fields)):
            raise RuntimeError(f"Unexpected legacy schema for {table}. Review before retrying.")
    if not any(u["column_names"] == ["digest"] for u in db.get_unique_constraints("security_recovery")):
        raise RuntimeError("Missing recovery digest uniqueness. Review before retrying.")
    for table, col in (("security_windows","until"), ("security_recovery","until"),
                       ("cms_history_v1","due"), ("cms_attempt_deadlines","due")):
        op.execute(f"CREATE INDEX IF NOT EXISTS ix_{table}_{col} ON {table} ({col})")
    if not any(c["name"] == "revoked_at" for c in db.get_columns("studio_recipients")):
        op.add_column("studio_recipients", sa.Column("revoked_at", sa.DateTime(timezone=True)))
    elif not any(c["name"] == "revoked_at" and getattr(c["type"], "timezone", False)
                 for c in db.get_columns("studio_recipients")):
        raise RuntimeError("Expected timezone-aware revoked_at")
    # Publishing is scoped by both workspace and module. Do not silently
    # disconnect an old publication if the source database is inconsistent.
    op.execute("LOCK TABLE cms_published_media, cms_content, cms_media_assets IN SHARE ROW EXCLUSIVE MODE")
    if op.get_bind().scalar(sa.text("""SELECT EXISTS (
        SELECT FROM cms_published_media p JOIN cms_content c ON p.content_id=c.id
        JOIN cms_media_assets a ON p.asset_id=a.id
        WHERE (a.workspace_id,a.module) IS DISTINCT FROM (c.workspace_id,c.module))""")):
        raise RuntimeError("Published media scope mismatch. Review links before retrying.")
    op.execute("""CREATE FUNCTION public.wm_check_media_scope() RETURNS trigger
        LANGUAGE plpgsql SET search_path = pg_catalog, public AS $$
        BEGIN
            IF NOT EXISTS (SELECT FROM public.cms_content c JOIN public.cms_media_assets a
                ON a.workspace_id=c.workspace_id AND a.module=c.module
                WHERE c.id=NEW.content_id AND a.id=NEW.asset_id) THEN
                RAISE EXCEPTION 'Published file outside content scope' USING ERRCODE = '23514';
            END IF;
            RETURN NEW;
        END $$""")
    op.execute("""CREATE TRIGGER wm_validate_media BEFORE INSERT OR UPDATE ON cms_published_media
        FOR EACH ROW EXECUTE FUNCTION public.wm_check_media_scope()""")
    op.execute("""CREATE FUNCTION public.wm_keep_scope() RETURNS trigger
        LANGUAGE plpgsql SET search_path = pg_catalog AS $$
        BEGIN
            IF (OLD.workspace_id,OLD.module) IS DISTINCT FROM (NEW.workspace_id,NEW.module) THEN
                RAISE EXCEPTION 'Cannot move an existing resource across scopes' USING ERRCODE = '23514';
            END IF;
            RETURN NEW;
        END $$""")
    for resource in ("cms_content", "cms_media_assets"):
        op.execute(f"""CREATE TRIGGER wm_keep_scope BEFORE UPDATE OF workspace_id,module ON {resource}
            FOR EACH ROW EXECUTE FUNCTION public.wm_keep_scope()""")
    for table, name, rule in RULES:
        op.execute(f"ALTER TABLE {table} ADD CONSTRAINT {name} {rule} NOT VALID")
        op.execute(f"ALTER TABLE {table} VALIDATE CONSTRAINT {name}")
    for table, name, columns in INDEXES:
        op.execute(f"CREATE INDEX {name} ON {table} ({columns})")


def downgrade():
    # A legacy reader cannot hide revoked submissions. Refuse to expose them.
    op.execute("SET LOCAL lock_timeout = '4s'")
    op.execute("LOCK TABLE studio_recipients IN SHARE ROW EXCLUSIVE MODE")
    if op.get_bind().scalar(sa.text("SELECT EXISTS (SELECT FROM studio_recipients WHERE revoked_at IS NOT NULL)")):
        raise RuntimeError("Archived assignments exist. Keep this schema and deploy a compatible reader.")
    for resource in ("cms_content", "cms_media_assets"):
        op.execute(f"DROP TRIGGER wm_keep_scope ON {resource}")
    op.execute("DROP TRIGGER wm_validate_media ON cms_published_media")
    op.execute("DROP FUNCTION public.wm_keep_scope()")
    op.execute("DROP FUNCTION public.wm_check_media_scope()")
    for table, name, columns in reversed(INDEXES):
        op.drop_index(name, table_name=table)
    for table, name, rule in reversed(RULES):
        op.execute(f"ALTER TABLE {table} DROP CONSTRAINT {name}")
    # Keep the nullable column and the four potentially pre-existing tables, including their data.
