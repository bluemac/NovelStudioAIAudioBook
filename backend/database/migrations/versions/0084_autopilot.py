"""Add persistent Autopilot runs without changing existing projects."""
from alembic import op
import sqlalchemy as sa

revision = '0084'
down_revision = '0083'
branch_labels = None
depends_on = None

def upgrade():
    op.create_table('autopilot_runs',
        sa.Column('id', sa.Integer, primary_key=True),
        sa.Column('novel_id', sa.Integer, sa.ForeignKey('novels.id'), nullable=False),
        sa.Column('source_text', sa.Text, nullable=False),
        sa.Column('source_hash', sa.String(64), nullable=False),
        sa.Column('settings_json', sa.Text, nullable=False),
        sa.Column('state_json', sa.Text, nullable=False, server_default='{}'),
        sa.Column('stage', sa.String(40), nullable=False),
        sa.Column('status', sa.String(30), nullable=False),
        sa.Column('progress', sa.Integer, nullable=False),
        sa.Column('error', sa.Text),
        sa.Column('cancel_requested', sa.Integer, nullable=False, server_default='0'),
        sa.Column('created_at', sa.DateTime, nullable=False),
        sa.Column('updated_at', sa.DateTime, nullable=False))
    op.create_index('ix_autopilot_runs_novel_id', 'autopilot_runs', ['novel_id'])
    op.create_index('ix_autopilot_runs_status', 'autopilot_runs', ['status'])

def downgrade():
    op.drop_index('ix_autopilot_runs_status', table_name='autopilot_runs')
    op.drop_index('ix_autopilot_runs_novel_id', table_name='autopilot_runs')
    op.drop_table('autopilot_runs')
