"""Initial PostgreSQL and pgvector schema."""

from alembic import op

revision = "0001_initial"
down_revision = None
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("CREATE EXTENSION IF NOT EXISTS vector")
    op.execute("CREATE EXTENSION IF NOT EXISTS pgcrypto")
    op.execute("""
    CREATE TABLE chunks (
        id TEXT PRIMARY KEY,
        book_id TEXT NOT NULL,
        book_title TEXT NOT NULL,
        author TEXT,
        section_id TEXT NOT NULL,
        section_order INTEGER NOT NULL,
        section_type TEXT,
        section_title TEXT,
        display_title TEXT,
        chapter_number INTEGER,
        part_number INTEGER,
        part_title TEXT,
        part_heading_explicit BOOLEAN,
        chunk_index INTEGER NOT NULL,
        chunk_count INTEGER NOT NULL,
        page_start INTEGER,
        page_end INTEGER,
        source_pages JSONB NOT NULL DEFAULT '[]',
        word_count INTEGER,
        token_count_estimate INTEGER,
        text TEXT NOT NULL,
        embedding_text TEXT NOT NULL,
        source_file TEXT,
        source_sha256 TEXT,
        document_path TEXT,
        content_hash TEXT,
        previous_chunk_id TEXT REFERENCES chunks(id),
        next_chunk_id TEXT REFERENCES chunks(id),
        embedding VECTOR,
        search_vector TSVECTOR GENERATED ALWAYS AS (to_tsvector('english', coalesce(embedding_text, ''))) STORED,
        metadata JSONB NOT NULL DEFAULT '{}',
        created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
        updated_at TIMESTAMPTZ NOT NULL DEFAULT now(),
        UNIQUE(section_order, chunk_index)
    )
    """)
    op.execute("CREATE INDEX chunks_search_idx ON chunks USING GIN(search_vector)")
    op.execute("CREATE INDEX chunks_order_idx ON chunks(section_order, chunk_index)")
    op.execute("CREATE INDEX chunks_section_idx ON chunks(section_id, chunk_index)")
    op.execute("CREATE INDEX chunks_chapter_idx ON chunks(chapter_number)")
    op.execute("""
    CREATE TABLE localization_profiles (
        id TEXT PRIMARY KEY, name TEXT NOT NULL, description TEXT, rules JSONB NOT NULL,
        examples JSONB NOT NULL DEFAULT '[]', enabled BOOLEAN NOT NULL DEFAULT true,
        created_at TIMESTAMPTZ NOT NULL DEFAULT now(), updated_at TIMESTAMPTZ NOT NULL DEFAULT now()
    )
    """)
    op.execute("""
    CREATE TABLE model_configs (
        id UUID PRIMARY KEY DEFAULT gen_random_uuid(), config_key TEXT UNIQUE NOT NULL,
        display_name TEXT NOT NULL, litellm_model TEXT NOT NULL, provider TEXT,
        api_key_env TEXT NOT NULL, api_base_env TEXT, role TEXT NOT NULL DEFAULT 'generator',
        parameters JSONB NOT NULL DEFAULT '{}', priority INTEGER NOT NULL DEFAULT 100,
        enabled BOOLEAN NOT NULL DEFAULT true, available BOOLEAN NOT NULL DEFAULT false,
        last_tested_at TIMESTAMPTZ, last_test_error TEXT,
        created_at TIMESTAMPTZ NOT NULL DEFAULT now(), updated_at TIMESTAMPTZ NOT NULL DEFAULT now()
    )
    """)
    op.execute("""
    CREATE TABLE runs (
        id UUID PRIMARY KEY DEFAULT gen_random_uuid(), comparison_group_id UUID,
        run_type TEXT NOT NULL, model_config_id UUID REFERENCES model_configs(id),
        profile_id TEXT REFERENCES localization_profiles(id), target_section_id TEXT,
        target_mode TEXT NOT NULL DEFAULT 'section', status TEXT NOT NULL,
        user_instruction TEXT, context_hash TEXT, prompt_version TEXT NOT NULL,
        output_title TEXT, output_text TEXT, candidate_output TEXT, error_type TEXT, error_message TEXT,
        started_at TIMESTAMPTZ NOT NULL DEFAULT now(), completed_at TIMESTAMPTZ, latency_ms INTEGER,
        input_tokens INTEGER, output_tokens INTEGER, total_tokens INTEGER,
        estimated_cost_usd NUMERIC(12,6), script_check_passed BOOLEAN,
        english_ratio_passed BOOLEAN, glossary_check_passed BOOLEAN, structure_check_passed BOOLEAN,
        reviewer_check_passed BOOLEAN, format_repair_attempted BOOLEAN NOT NULL DEFAULT false,
        language_repair_attempted BOOLEAN NOT NULL DEFAULT false,
        validation_details JSONB NOT NULL DEFAULT '{}', metadata JSONB NOT NULL DEFAULT '{}',
        CONSTRAINT runs_status_check CHECK (status IN ('started','generating','validating','repairing','completed','validation_failed','provider_failed','failed'))
    )
    """)
    op.execute("""
    CREATE TABLE retrieved_chunks (
        run_id UUID REFERENCES runs(id) ON DELETE CASCADE,
        chunk_id TEXT REFERENCES chunks(id), rank INTEGER NOT NULL, retrieval_score REAL,
        dense_score REAL, lexical_score REAL, retrieval_reason TEXT,
        PRIMARY KEY(run_id, chunk_id)
    )
    """)
    op.execute("""
    CREATE TABLE adaptation_provenance (
        id UUID PRIMARY KEY DEFAULT gen_random_uuid(), run_id UUID REFERENCES runs(id) ON DELETE CASCADE,
        paragraph_index INTEGER NOT NULL, paragraph_text TEXT NOT NULL, source_chunk_ids TEXT[] NOT NULL,
        transformation_type TEXT NOT NULL, created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
        UNIQUE(run_id, paragraph_index),
        CONSTRAINT provenance_type_check CHECK (transformation_type IN ('direct_adaptation','cultural_substitution','localization_addition'))
    )
    """)
    op.execute("""
    CREATE TABLE app_settings (
        key TEXT PRIMARY KEY, value JSONB NOT NULL, updated_at TIMESTAMPTZ NOT NULL DEFAULT now()
    )
    """)


def downgrade() -> None:
    op.execute("DROP TABLE IF EXISTS app_settings")
    op.execute("DROP TABLE IF EXISTS adaptation_provenance")
    op.execute("DROP TABLE IF EXISTS retrieved_chunks")
    op.execute("DROP TABLE IF EXISTS runs")
    op.execute("DROP TABLE IF EXISTS model_configs")
    op.execute("DROP TABLE IF EXISTS localization_profiles")
    op.execute("DROP TABLE IF EXISTS chunks")

