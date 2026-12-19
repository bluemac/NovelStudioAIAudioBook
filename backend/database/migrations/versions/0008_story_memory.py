"""Add chapter-indexed continuity facts."""
from alembic import op
import sqlalchemy as sa
revision = '0008'
down_revision = '0007'
branch_labels = None
depends_on = None

def upgrade():
    op.create_table('story_facts',
        sa.Column('id', sa.Integer(), primary_key=True),
        sa.Column('novel_id', sa.Integer(), sa.ForeignKey('novels.id'), nullable=False),
        sa.Column('category', sa.String(32), nullable=False),
        sa.Column('subject', sa.String(200), nullable=False),
        sa.Column('content', sa.Text(), nullable=False),
        sa.Column('start_chapter', sa.Integer(), nullable=False),
        sa.Column('end_chapter', sa.Integer(), nullable=True),
        sa.Column('created_at', sa.DateTime(), nullable=False))
    op.create_index('ix_story_facts_novel_chapter', 'story_facts', ['novel_id','start_chapter'])

def downgrade():
    op.drop_index('ix_story_facts_novel_chapter', table_name='story_facts')
    op.drop_table('story_facts')
