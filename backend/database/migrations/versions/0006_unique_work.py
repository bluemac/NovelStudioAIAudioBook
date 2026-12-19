"""Prevent duplicate episode numbers and concurrent jobs for a chapter."""
from alembic import op
import sqlalchemy as sa
revision = '0006'
down_revision = '0005'
branch_labels = None
depends_on = None

def upgrade():
    op.create_index('uq_chapter_novel_number', 'chapters', ['novel_id','number'], unique=True)
    op.create_index('uq_active_job_chapter', 'jobs', ['chapter_id'], unique=True,
                    sqlite_where=sa.text("status IN ('queued', 'running')"))

def downgrade():
    op.drop_index('uq_active_job_chapter', table_name='jobs')
    op.drop_index('uq_chapter_novel_number', table_name='chapters')
