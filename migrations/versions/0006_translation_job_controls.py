"""Add safe translation job controls and concurrency guards."""

from alembic import op

revision = "0006_translation_job_controls"
down_revision = "0005_translation_fk_indexes"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("ALTER TABLE translation_jobs DROP CONSTRAINT translation_jobs_status_check")
    op.execute("""
        ALTER TABLE translation_jobs ADD CONSTRAINT translation_jobs_status_check CHECK
        (status IN ('pending','running','paused','completed','review_required','cancelled','failed'))
    """)
    # Existing installations may already contain duplicate active jobs. Preserve the
    # job with the most completed work and cancel the rest before adding the guard.
    op.execute("""
        WITH ranked AS (
            SELECT j.id,
                   row_number() OVER (
                       PARTITION BY j.book_id
                       ORDER BY count(s.id) FILTER (WHERE s.status IN ('completed','flagged')) DESC,
                                j.created_at ASC,
                                j.id ASC
                   ) AS position
            FROM translation_jobs j
            LEFT JOIN translation_segments s ON s.job_id = j.id
            WHERE j.status IN ('pending','running','paused')
            GROUP BY j.id, j.book_id, j.created_at
        )
        UPDATE translation_jobs
        SET status = 'cancelled', completed_at = now(),
            error_message = 'Duplicate active job cancelled when job controls were enabled'
        WHERE id IN (SELECT id FROM ranked WHERE position > 1)
    """)
    op.execute("""
        WITH ranked AS (
            SELECT id,
                   row_number() OVER (
                       PARTITION BY job_id
                       ORDER BY processing_started_at ASC NULLS LAST, id ASC
                   ) AS position
            FROM translation_segments
            WHERE status = 'processing'
        )
        UPDATE translation_segments
        SET status = 'pending', processing_started_at = NULL,
            error_message = 'Recovered duplicate in-flight passage claim'
        WHERE id IN (SELECT id FROM ranked WHERE position > 1)
    """)
    op.execute("""
        CREATE UNIQUE INDEX translation_jobs_one_active_per_book_idx
        ON translation_jobs(book_id)
        WHERE status IN ('pending','running','paused')
    """)
    op.execute("""
        CREATE UNIQUE INDEX translation_segments_one_processing_per_job_idx
        ON translation_segments(job_id)
        WHERE status = 'processing'
    """)


def downgrade() -> None:
    op.execute("DROP INDEX IF EXISTS translation_segments_one_processing_per_job_idx")
    op.execute("DROP INDEX IF EXISTS translation_jobs_one_active_per_book_idx")
    op.execute("UPDATE translation_jobs SET status='pending' WHERE status='paused'")
    op.execute("UPDATE translation_jobs SET status='failed' WHERE status='cancelled'")
    op.execute("ALTER TABLE translation_jobs DROP CONSTRAINT translation_jobs_status_check")
    op.execute("""
        ALTER TABLE translation_jobs ADD CONSTRAINT translation_jobs_status_check CHECK
        (status IN ('pending','running','completed','review_required','failed'))
    """)
