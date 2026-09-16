"""Cover remaining translation and chat foreign keys."""

from alembic import op

revision = "0005_translation_fk_indexes"
down_revision = "0004_translation_and_chat"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_index("translation_jobs_profile_idx", "translation_jobs", ["profile_id"])
    op.create_index("chat_threads_profile_idx", "chat_threads", ["profile_id"])


def downgrade() -> None:
    op.drop_index("chat_threads_profile_idx", table_name="chat_threads")
    op.drop_index("translation_jobs_profile_idx", table_name="translation_jobs")
