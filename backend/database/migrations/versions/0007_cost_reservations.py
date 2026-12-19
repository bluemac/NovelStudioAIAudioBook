"""Persist per-job limits and conservative provider cost reservations."""
from alembic import op
import sqlalchemy as sa
revision = '0007'
down_revision = '0006'
branch_labels = None
depends_on = None

def upgrade():
    op.add_column('jobs', sa.Column('max_cost_micros', sa.Integer(), nullable=False, server_default='0'))
    op.add_column('jobs', sa.Column('monthly_limit_micros', sa.Integer(), nullable=False, server_default='0'))
    op.add_column('jobs', sa.Column('estimate_micros', sa.Integer(), nullable=False, server_default='0'))
    op.add_column('jobs', sa.Column('reserved_micros', sa.Integer(), nullable=False, server_default='0'))
    op.create_table('usage_reservations', sa.Column('id', sa.Integer(), primary_key=True),
        sa.Column('job_id', sa.Integer(), sa.ForeignKey('jobs.id'), nullable=False),
        sa.Column('provider', sa.String(40), nullable=False), sa.Column('category', sa.String(40), nullable=False),
        sa.Column('amount_micros', sa.Integer(), nullable=False), sa.Column('status', sa.String(30), nullable=False),
        sa.Column('usage_json', sa.Text(), nullable=True), sa.Column('created_at', sa.DateTime(), nullable=False))
    op.create_index('ix_usage_reservations_created_at', 'usage_reservations', ['created_at'])

def downgrade():
    op.drop_index('ix_usage_reservations_created_at', table_name='usage_reservations')
    op.drop_table('usage_reservations')
    with op.batch_alter_table('jobs') as batch:
        batch.drop_column('reserved_micros'); batch.drop_column('estimate_micros'); batch.drop_column('monthly_limit_micros'); batch.drop_column('max_cost_micros')
