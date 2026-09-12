"""Add covering indexes for foreign-key access paths."""

from alembic import op

revision = "0003_fk_indexes"
down_revision = "0002_private_cloud"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_index("chunks_previous_chunk_idx", "chunks", ["previous_chunk_id"])
    op.create_index("chunks_next_chunk_idx", "chunks", ["next_chunk_id"])
    op.create_index("runs_profile_idx", "runs", ["profile_id"])


def downgrade() -> None:
    op.drop_index("runs_profile_idx", table_name="runs")
    op.drop_index("chunks_next_chunk_idx", table_name="chunks")
    op.drop_index("chunks_previous_chunk_idx", table_name="chunks")
