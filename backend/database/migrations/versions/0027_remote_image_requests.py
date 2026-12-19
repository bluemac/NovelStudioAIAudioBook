"""Persist billable remote image intents before sending requests."""
from alembic import op
import sqlalchemy as sa

revision = '0027'
down_revision = '0026'
branch_labels = None
depends_on = None


def upgrade():
    op.create_table('remote_image_requests',
        sa.Column('id', sa.Integer(), primary_key=True),
        sa.Column('job_id', sa.Integer(), sa.ForeignKey('jobs.id'), nullable=False),
        sa.Column('cache_key', sa.String(64), nullable=False),
        sa.Column('reservation_id', sa.Integer(), sa.ForeignKey('usage_reservations.id'), nullable=False),
        sa.Column('remote_id', sa.String(128), nullable=True),
        sa.Column('created_at', sa.DateTime(), nullable=False),
        sa.UniqueConstraint('job_id', 'cache_key', name='uq_remote_image_job_cache'))
    op.create_index('ix_remote_image_requests_job_id', 'remote_image_requests', ['job_id'])


def downgrade():
    op.drop_index('ix_remote_image_requests_job_id', table_name='remote_image_requests')
    op.drop_table('remote_image_requests')
