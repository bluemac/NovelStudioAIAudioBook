"""Bounded recurring schedules linked to immutable job snapshots."""
from alembic import op
import sqlalchemy as sa

revision = '0041'
down_revision = '0040'
branch_labels = None
depends_on = None

def upgrade():
    op.create_table('recurring_series',
        sa.Column('id', sa.Integer(), primary_key=True),
        sa.Column('template_job_id', sa.Integer(), sa.ForeignKey('jobs.id'), nullable=False, unique=True),
        sa.Column('interval_hours', sa.Integer(), nullable=False),
        sa.Column('max_occurrences', sa.Integer(), nullable=False),
        sa.Column('status', sa.String(20), nullable=False),
        sa.Column('created_at', sa.DateTime(), nullable=False))
    op.create_table('recurring_occurrences',
        sa.Column('id', sa.Integer(), primary_key=True),
        sa.Column('series_id', sa.Integer(), sa.ForeignKey('recurring_series.id'), nullable=False),
        sa.Column('job_id', sa.Integer(), sa.ForeignKey('jobs.id'), nullable=False, unique=True),
        sa.Column('number', sa.Integer(), nullable=False),
        sa.UniqueConstraint('series_id', 'number', name='uq_recurring_occurrence'))
    op.create_index('ix_recurring_occurrences_series_id', 'recurring_occurrences', ['series_id'])

def downgrade():
    op.drop_index('ix_recurring_occurrences_series_id', table_name='recurring_occurrences')
    op.drop_table('recurring_occurrences')
    op.drop_table('recurring_series')
