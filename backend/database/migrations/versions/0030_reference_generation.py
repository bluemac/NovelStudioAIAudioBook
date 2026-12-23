"""Persist reviewable local reference-sheet generation jobs."""
from alembic import op
import sqlalchemy as sa
revision = '0030'
down_revision = '0029'
branch_labels = None
depends_on = None

def upgrade():
    op.add_column('character_reference_items', sa.Column('generation_json', sa.Text(), nullable=True))
    op.create_table('reference_generation_jobs',
        sa.Column('id', sa.Integer(), primary_key=True),
        sa.Column('character_id', sa.Integer(), sa.ForeignKey('characters.id'), nullable=False),
        sa.Column('status', sa.String(30), nullable=False), sa.Column('prompt', sa.Text(), nullable=False),
        sa.Column('image_config', sa.Text(), nullable=False), sa.Column('error', sa.Text(), nullable=True),
        sa.Column('cancel_requested', sa.Integer(), nullable=False, server_default='0'),
        sa.Column('reference_id', sa.Integer(), sa.ForeignKey('character_reference_items.id'), nullable=True),
        sa.Column('created_at', sa.DateTime(), nullable=False))
    op.create_index('ix_reference_generation_jobs_character_id', 'reference_generation_jobs', ['character_id'])
    op.create_index('uq_active_reference_generation', 'reference_generation_jobs', ['character_id'], unique=True, sqlite_where=sa.text("status IN ('queued', 'running')"))

def downgrade():
    op.drop_index('uq_active_reference_generation', table_name='reference_generation_jobs')
    op.drop_index('ix_reference_generation_jobs_character_id', table_name='reference_generation_jobs')
    op.drop_table('reference_generation_jobs')
    with op.batch_alter_table('character_reference_items') as batch:
        batch.drop_column('generation_json')
