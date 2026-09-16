"""Resumable whole-book translation, loss audit, and source-grounded chat."""

from alembic import op

revision = "0004_translation_and_chat"
down_revision = "0003_fk_indexes"
branch_labels = None
depends_on = None

TABLES = ("translation_jobs", "translation_segments", "chat_threads", "chat_messages")


def upgrade() -> None:
    op.execute("""
    CREATE TABLE translation_jobs (
        id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
        book_id TEXT NOT NULL, book_title TEXT NOT NULL,
        model_config_id UUID NOT NULL REFERENCES model_configs(id),
        profile_id TEXT NOT NULL REFERENCES localization_profiles(id),
        status TEXT NOT NULL DEFAULT 'pending',
        total_segments INTEGER NOT NULL CHECK (total_segments > 0),
        source_words INTEGER NOT NULL CHECK (source_words >= 0),
        source_characters INTEGER NOT NULL CHECK (source_characters >= 0),
        error_message TEXT,
        created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
        started_at TIMESTAMPTZ, completed_at TIMESTAMPTZ,
        updated_at TIMESTAMPTZ NOT NULL DEFAULT now(),
        CONSTRAINT translation_jobs_status_check CHECK
          (status IN ('pending','running','completed','review_required','failed'))
    )
    """)
    op.execute("CREATE INDEX translation_jobs_created_idx ON translation_jobs(created_at DESC)")
    op.execute("CREATE INDEX translation_jobs_model_idx ON translation_jobs(model_config_id)")
    op.execute("""
    CREATE TABLE translation_segments (
        id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
        job_id UUID NOT NULL REFERENCES translation_jobs(id) ON DELETE CASCADE,
        chunk_id TEXT NOT NULL REFERENCES chunks(id),
        section_id TEXT NOT NULL, section_title TEXT NOT NULL,
        section_order INTEGER NOT NULL, chunk_index INTEGER NOT NULL,
        source_text TEXT NOT NULL, source_hash TEXT NOT NULL,
        source_words INTEGER NOT NULL CHECK (source_words >= 0),
        source_characters INTEGER NOT NULL CHECK (source_characters >= 0),
        source_paragraphs INTEGER NOT NULL CHECK (source_paragraphs > 0),
        translated_text TEXT, translated_hash TEXT,
        translated_words INTEGER CHECK (translated_words >= 0),
        translated_characters INTEGER CHECK (translated_characters >= 0),
        translated_paragraphs INTEGER CHECK (translated_paragraphs >= 0),
        status TEXT NOT NULL DEFAULT 'pending',
        loss_flags JSONB NOT NULL DEFAULT '[]', validation_details JSONB NOT NULL DEFAULT '{}',
        input_tokens INTEGER, output_tokens INTEGER, total_tokens INTEGER,
        estimated_cost_usd NUMERIC(12,6), attempt_count INTEGER NOT NULL DEFAULT 0,
        processing_started_at TIMESTAMPTZ, completed_at TIMESTAMPTZ, error_message TEXT,
        created_at TIMESTAMPTZ NOT NULL DEFAULT now(), updated_at TIMESTAMPTZ NOT NULL DEFAULT now(),
        UNIQUE(job_id, chunk_id),
        CONSTRAINT translation_segments_status_check CHECK
          (status IN ('pending','processing','completed','flagged','failed'))
    )
    """)
    op.execute("CREATE INDEX translation_segments_queue_idx ON translation_segments(job_id,status,section_order,chunk_index)")
    op.execute("CREATE INDEX translation_segments_chunk_idx ON translation_segments(chunk_id)")
    op.execute("""
    CREATE TABLE chat_threads (
        id UUID PRIMARY KEY DEFAULT gen_random_uuid(), title TEXT NOT NULL,
        scope TEXT NOT NULL, section_id TEXT,
        model_config_id UUID NOT NULL REFERENCES model_configs(id),
        profile_id TEXT NOT NULL REFERENCES localization_profiles(id),
        created_at TIMESTAMPTZ NOT NULL DEFAULT now(), updated_at TIMESTAMPTZ NOT NULL DEFAULT now(),
        CONSTRAINT chat_threads_scope_check CHECK
          ((scope='whole_book' AND section_id IS NULL) OR (scope='section' AND section_id IS NOT NULL))
    )
    """)
    op.execute("CREATE INDEX chat_threads_created_idx ON chat_threads(created_at DESC)")
    op.execute("CREATE INDEX chat_threads_model_idx ON chat_threads(model_config_id)")
    op.execute("CREATE INDEX chat_threads_section_idx ON chat_threads(section_id)")
    op.execute("""
    CREATE TABLE chat_messages (
        id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
        thread_id UUID NOT NULL REFERENCES chat_threads(id) ON DELETE CASCADE,
        role TEXT NOT NULL CHECK (role IN ('user','assistant')),
        content TEXT NOT NULL, status TEXT NOT NULL DEFAULT 'completed',
        source_chunk_ids TEXT[] NOT NULL DEFAULT '{}',
        input_tokens INTEGER, output_tokens INTEGER, total_tokens INTEGER,
        estimated_cost_usd NUMERIC(12,6), error_message TEXT,
        created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
        CONSTRAINT chat_messages_status_check CHECK (status IN ('pending','completed','failed'))
    )
    """)
    op.execute("CREATE INDEX chat_messages_thread_created_idx ON chat_messages(thread_id,created_at,id)")

    for table in TABLES:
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
    op.execute("DROP TABLE IF EXISTS chat_messages")
    op.execute("DROP TABLE IF EXISTS chat_threads")
    op.execute("DROP TABLE IF EXISTS translation_segments")
    op.execute("DROP TABLE IF EXISTS translation_jobs")
