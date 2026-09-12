"""Private single-owner cloud access and durable request reservations."""
from alembic import op

revision = "0002_private_cloud"
down_revision = "0001_initial"
branch_labels = None
depends_on = None

TABLES = ("chunks", "localization_profiles", "model_configs", "runs", "retrieved_chunks", "adaptation_provenance", "app_settings", "workflow_requests", "generation_lease", "login_attempts", "alembic_version")


def upgrade():
    op.execute("""CREATE TABLE workflow_requests (
        request_key TEXT PRIMARY KEY, request_hash TEXT NOT NULL,
        model_count INTEGER NOT NULL CHECK (model_count BETWEEN 1 AND 3),
        status TEXT NOT NULL CHECK (status IN ('pending','completed','failed')),
        response JSONB, created_at TIMESTAMPTZ NOT NULL DEFAULT now()
    )""")
    op.execute("""CREATE TABLE generation_lease (
        id INTEGER PRIMARY KEY CHECK(id = 1), owner TEXT NOT NULL, expires_at TIMESTAMPTZ NOT NULL
    )""")
    op.execute("CREATE TABLE login_attempts (id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY, attempted_at TIMESTAMPTZ NOT NULL DEFAULT now())")
    op.execute("CREATE INDEX login_attempts_time_idx ON login_attempts(attempted_at)")
    op.execute("CREATE INDEX runs_started_idx ON runs(started_at DESC)")
    op.execute("CREATE INDEX runs_model_idx ON runs(model_config_id)")
    op.execute("CREATE INDEX runs_comparison_idx ON runs(comparison_group_id)")
    op.execute("CREATE INDEX retrieved_chunks_chunk_idx ON retrieved_chunks(chunk_id)")
    for table in TABLES:
        op.execute(f"ALTER TABLE public.{table} ENABLE ROW LEVEL SECURITY")
        # Browser clients cannot use Supabase Data API to bypass owner authentication.
        # On plain local PostgreSQL the Supabase roles do not exist.
        op.execute(f"""DO $$ BEGIN
            IF EXISTS (SELECT FROM pg_roles WHERE rolname='anon') THEN
                REVOKE ALL ON TABLE public.{table} FROM anon;
            END IF;
            IF EXISTS (SELECT FROM pg_roles WHERE rolname='authenticated') THEN
                REVOKE ALL ON TABLE public.{table} FROM authenticated;
            END IF;
        END $$""")


def downgrade():
    # Keep privacy controls on the existing data even after a downgrade.
    op.execute("DROP TABLE login_attempts, generation_lease, workflow_requests")
    for index in ("runs_started_idx", "runs_model_idx", "runs_comparison_idx", "retrieved_chunks_chunk_idx"):
        op.execute(f"DROP INDEX IF EXISTS {index}")
