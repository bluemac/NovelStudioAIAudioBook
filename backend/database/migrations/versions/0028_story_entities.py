"""Add reviewable links from continuity facts to chapter-scoped entities."""
from alembic import op
import sqlalchemy as sa
revision = '0028'
down_revision = '0027'
branch_labels = None
depends_on = None


def upgrade():
    op.create_table('story_entities', sa.Column('id', sa.Integer(), primary_key=True),
        sa.Column('novel_id', sa.Integer(), sa.ForeignKey('novels.id'), nullable=False),
        sa.Column('category', sa.String(32), nullable=False), sa.Column('name', sa.String(200), nullable=False),
        sa.Column('normalized_name', sa.String(200), nullable=False), sa.Column('known_from', sa.Integer(), nullable=False),
        sa.Column('character_id', sa.Integer(), sa.ForeignKey('characters.id'), nullable=True),
        sa.UniqueConstraint('novel_id', 'character_id', name='uq_story_entity_character'))
    op.create_index('ix_story_entities_novel_id', 'story_entities', ['novel_id'])
    op.create_table('story_fact_entities', sa.Column('id', sa.Integer(), primary_key=True),
        sa.Column('fact_id', sa.Integer(), sa.ForeignKey('story_facts.id'), nullable=False),
        sa.Column('entity_id', sa.Integer(), sa.ForeignKey('story_entities.id'), nullable=False),
        sa.UniqueConstraint('fact_id', 'entity_id', name='uq_story_fact_entity'))
    op.create_index('ix_story_fact_entities_fact_id', 'story_fact_entities', ['fact_id'])
    op.create_index('ix_story_fact_entities_entity_id', 'story_fact_entities', ['entity_id'])


def downgrade():
    op.drop_index('ix_story_fact_entities_entity_id', table_name='story_fact_entities')
    op.drop_index('ix_story_fact_entities_fact_id', table_name='story_fact_entities')
    op.drop_table('story_fact_entities')
    op.drop_index('ix_story_entities_novel_id', table_name='story_entities')
    op.drop_table('story_entities')
