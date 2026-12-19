"""Store chapter-sourced continuity proposals pending human review."""
from alembic import op
import sqlalchemy as sa

revision = '0017'
down_revision = '0016'
branch_labels = None
depends_on = None

def upgrade():
    op.create_table('continuity_proposals', sa.Column('id', sa.Integer(), primary_key=True),
        sa.Column('chapter_id', sa.Integer(), sa.ForeignKey('chapters.id'), nullable=False),
        sa.Column('fingerprint', sa.String(64), nullable=False), sa.Column('data_json', sa.Text(), nullable=False),
        sa.Column('status', sa.String(16), nullable=False, server_default='pending'),
        sa.Column('accepted_fact_id', sa.Integer(), sa.ForeignKey('story_facts.id')),
        sa.Column('created_at', sa.DateTime(), nullable=False),
        sa.UniqueConstraint('chapter_id', 'fingerprint', name='uq_continuity_proposal_fingerprint'))
    op.create_index('ix_continuity_proposals_chapter_id', 'continuity_proposals', ['chapter_id'])

def downgrade():
    op.drop_index('ix_continuity_proposals_chapter_id', table_name='continuity_proposals')
    op.drop_table('continuity_proposals')
