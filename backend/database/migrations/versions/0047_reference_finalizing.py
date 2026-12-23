"""Treat reference jobs being finalized as active for uniqueness."""
from alembic import op
import sqlalchemy as sa

revision = '0047'
down_revision = '0046'
branch_labels = None
depends_on = None


def upgrade():
    # Never silently discard work if an older database contains conflicting jobs.
    conflict = op.get_bind().execute(sa.text("""
        SELECT character_id FROM reference_generation_jobs
        WHERE status IN ('queued', 'running', 'finalizing')
        GROUP BY character_id HAVING COUNT(*) > 1 LIMIT 1
    """)).first()
    if conflict:
        raise RuntimeError('Cannot update reference-job constraint: resolve overlapping active jobs before upgrading.')
    op.drop_index('uq_active_reference_generation', table_name='reference_generation_jobs')
    op.create_index('uq_active_reference_generation', 'reference_generation_jobs', ['character_id'],
                    unique=True, sqlite_where=sa.text("status IN ('queued', 'running', 'finalizing')"))


def downgrade():
    op.drop_index('uq_active_reference_generation', table_name='reference_generation_jobs')
    op.create_index('uq_active_reference_generation', 'reference_generation_jobs', ['character_id'],
                    unique=True, sqlite_where=sa.text("status IN ('queued', 'running')"))
