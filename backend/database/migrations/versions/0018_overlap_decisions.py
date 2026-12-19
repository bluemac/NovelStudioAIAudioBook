"""Remember human decisions on a particular version of a fact pair."""
from alembic import op
import sqlalchemy as sa

revision = '0018'
down_revision = '0017'
branch_labels = None
depends_on = None

def upgrade():
    op.create_table('overlap_decisions', sa.Column('id', sa.Integer(), primary_key=True),
        sa.Column('novel_id', sa.Integer(), sa.ForeignKey('novels.id'), nullable=False),
        sa.Column('first_id', sa.Integer(), sa.ForeignKey('story_facts.id'), nullable=False),
        sa.Column('second_id', sa.Integer(), sa.ForeignKey('story_facts.id'), nullable=False),
        sa.Column('signature', sa.String(64), nullable=False), sa.Column('decision', sa.String(16), nullable=False),
        sa.Column('created_at', sa.DateTime(), nullable=False),
        sa.UniqueConstraint('first_id', 'second_id', name='uq_overlap_decision_pair'))
    op.create_index('ix_overlap_decisions_novel_id', 'overlap_decisions', ['novel_id'])

def downgrade():
    op.drop_index('ix_overlap_decisions_novel_id', table_name='overlap_decisions')
    op.drop_table('overlap_decisions')
