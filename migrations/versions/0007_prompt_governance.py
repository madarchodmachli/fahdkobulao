"""Canonical prompt governance and immutable AI run audit."""

from alembic import op


revision = "0007_prompt_governance"
down_revision = "0006_translation_job_controls"
branch_labels = None
depends_on = None


PRIVATE_TABLES = ("prompt_base_versions", "prompt_addendum_versions", "ai_runs")


def upgrade() -> None:
    op.execute("""
        CREATE TABLE prompt_base_versions (
            id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
            version INTEGER NOT NULL UNIQUE CHECK (version > 0),
            content TEXT NOT NULL,
            sha256 TEXT NOT NULL CHECK (length(sha256) = 64),
            created_at TIMESTAMPTZ NOT NULL DEFAULT now()
        )
    """)
    op.execute("""
        CREATE TABLE prompt_addendum_versions (
            id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
            version INTEGER NOT NULL UNIQUE CHECK (version > 0),
            content TEXT NOT NULL,
            sha256 TEXT NOT NULL CHECK (length(sha256) = 64),
            created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
            created_by TEXT NOT NULL,
            note TEXT NOT NULL DEFAULT '',
            is_active BOOLEAN NOT NULL DEFAULT false
        )
    """)
    op.execute("""
        CREATE UNIQUE INDEX prompt_addendum_one_active_idx
        ON prompt_addendum_versions ((is_active)) WHERE is_active
    """)
    op.execute("CREATE INDEX prompt_addendum_created_idx ON prompt_addendum_versions(created_at DESC, version DESC)")
    op.execute("""
        CREATE TABLE ai_runs (
            id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
            created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
            mode TEXT NOT NULL CHECK (mode IN ('adapt_chapter','analyze','discuss')),
            chapter_number INTEGER,
            model TEXT NOT NULL,
            params_json JSONB NOT NULL,
            base_version INTEGER NOT NULL,
            base_sha256 TEXT NOT NULL CHECK (length(base_sha256) = 64),
            addendum_version INTEGER,
            addendum_sha256 TEXT CHECK (addendum_sha256 IS NULL OR length(addendum_sha256) = 64),
            assembled_prompt_sha256 TEXT NOT NULL CHECK (length(assembled_prompt_sha256) = 64),
            assembled_prompt_text TEXT NOT NULL,
            input_text TEXT NOT NULL,
            output_text TEXT,
            finish_reason TEXT,
            validation_json JSONB NOT NULL DEFAULT '{}',
            status TEXT NOT NULL CHECK (status IN ('started','completed','failed','incomplete'))
        )
    """)
    op.execute("CREATE INDEX ai_runs_created_idx ON ai_runs(created_at DESC, id DESC)")
    op.execute("CREATE INDEX ai_runs_mode_idx ON ai_runs(mode, created_at DESC)")
    op.execute("ALTER TABLE runs ADD COLUMN ai_run_id UUID REFERENCES ai_runs(id)")
    op.execute("ALTER TABLE translation_segments ADD COLUMN ai_run_id UUID REFERENCES ai_runs(id)")
    op.execute("ALTER TABLE chat_messages ADD COLUMN ai_run_id UUID REFERENCES ai_runs(id)")
    op.execute("CREATE INDEX runs_ai_run_idx ON runs(ai_run_id)")
    op.execute("CREATE INDEX translation_segments_ai_run_idx ON translation_segments(ai_run_id)")
    op.execute("CREATE INDEX chat_messages_ai_run_idx ON chat_messages(ai_run_id)")

    for table in PRIVATE_TABLES:
        op.execute(f"ALTER TABLE public.{table} ENABLE ROW LEVEL SECURITY")
        op.execute(f"""DO $$ BEGIN
            IF EXISTS (SELECT FROM pg_roles WHERE rolname='anon') THEN
                REVOKE ALL ON TABLE public.{table} FROM anon;
            END IF;
            IF EXISTS (SELECT FROM pg_roles WHERE rolname='authenticated') THEN
                REVOKE ALL ON TABLE public.{table} FROM authenticated;
            END IF;
        END $$""")


def downgrade() -> None:
    op.execute("DROP INDEX IF EXISTS chat_messages_ai_run_idx")
    op.execute("DROP INDEX IF EXISTS translation_segments_ai_run_idx")
    op.execute("DROP INDEX IF EXISTS runs_ai_run_idx")
    op.execute("ALTER TABLE chat_messages DROP COLUMN IF EXISTS ai_run_id")
    op.execute("ALTER TABLE translation_segments DROP COLUMN IF EXISTS ai_run_id")
    op.execute("ALTER TABLE runs DROP COLUMN IF EXISTS ai_run_id")
    op.execute("DROP TABLE IF EXISTS ai_runs")
    op.execute("DROP TABLE IF EXISTS prompt_addendum_versions")
    op.execute("DROP TABLE IF EXISTS prompt_base_versions")
