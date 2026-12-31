-- Optional. Run once with psql as the schema owner after migration on PostgreSQL.
-- Grant to a NEW dedicated NOLOGIN group. No change to any existing account.
\set ON_ERROR_STOP on
BEGIN;
CREATE ROLE wemath_runtime NOLOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOBYPASSRLS;
GRANT USAGE ON SCHEMA public, wemath_curriculum TO wemath_runtime;
GRANT SELECT ON wemath_curriculum.books, wemath_curriculum.units, wemath_curriculum.lessons,
    public.roles TO wemath_runtime;
GRANT SELECT, INSERT ON public.cms_audit, public.user_roles TO wemath_runtime;
GRANT SELECT, INSERT, UPDATE ON public.users, public.student_profiles, public.lesson_progress,
    public.assessment_results, public.platform_teacher_profiles, public.platform_teacher_documents,
    public.platform_entries, public.platform_competition_notifications, public.cms_exam_bank,
    public.cms_workspaces, public.cms_staff_profiles, public.activity_attempts, public.teacher_games,
    public.studio_classes, public.studio_recipients, public.studio_tasks, public.daily_attempts,
    public.student_signals, public.notice_reads, public.daily_challenges, public.cms_content,
    public.cms_history_v1 TO wemath_runtime;
GRANT SELECT, INSERT, UPDATE, DELETE ON public.parent_children, public.cms_memberships,
    public.cms_lesson_resources, public.cms_media_assets, public.cms_published_media,
    public.studio_members, public.cms_coverage_assignments, public.security_recovery,
    public.cms_attempt_deadlines, public.security_windows TO wemath_runtime;
-- Limit sequences to the tables above, including Postgres SERIAL columns.
DO $$
DECLARE seq text;
BEGIN
    FOR seq IN SELECT pg_get_serial_sequence(format('%I.%I', table_schema, table_name), column_name)
        FROM information_schema.columns WHERE table_schema='public'
        AND has_table_privilege('wemath_runtime',format('%I.%I',table_schema,table_name),'INSERT')
        AND (column_default LIKE 'nextval(%' OR is_identity='YES')
    LOOP
        IF seq IS NOT NULL THEN
            EXECUTE format('GRANT USAGE ON SEQUENCE %s TO wemath_runtime', seq);
        END IF;
    END LOOP;
    IF has_schema_privilege('wemath_runtime','public','CREATE') THEN
        RAISE EXCEPTION 'Inherited CREATE on public. Review database defaults first.';
    END IF;
END $$;
COMMIT;
