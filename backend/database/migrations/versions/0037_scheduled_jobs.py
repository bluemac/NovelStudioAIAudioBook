"""Persist one-time UTC scheduled production jobs."""
from alembic import op
import sqlalchemy as sa
revision='0037'
down_revision='0036'
branch_labels=None
depends_on=None

def upgrade():
    op.add_column('jobs',sa.Column('scheduled_at',sa.DateTime(),nullable=True))
    op.create_index('ix_jobs_status_scheduled_at','jobs',['status','scheduled_at'])
def downgrade():
    op.drop_index('ix_jobs_status_scheduled_at',table_name='jobs')
    with op.batch_alter_table('jobs') as batch: batch.drop_column('scheduled_at')
