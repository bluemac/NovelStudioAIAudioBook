"""Add character editorial profiles and scoped aliases."""
from alembic import op
import sqlalchemy as sa

revision = '0016'
down_revision = '0015'
branch_labels = None
depends_on = None

def upgrade():
    op.create_table('character_profiles', sa.Column('character_id', sa.Integer(), sa.ForeignKey('characters.id'), primary_key=True), sa.Column('profile_json', sa.Text(), nullable=False, server_default='{}'))
    op.create_table('character_aliases', sa.Column('id', sa.Integer(), primary_key=True), sa.Column('novel_id', sa.Integer(), sa.ForeignKey('novels.id'), nullable=False), sa.Column('character_id', sa.Integer(), sa.ForeignKey('characters.id'), nullable=False), sa.Column('name', sa.String(200), nullable=False), sa.Column('normalized', sa.String(200), nullable=False), sa.UniqueConstraint('novel_id', 'normalized', name='uq_character_alias_novel_name'))
    op.create_index('ix_character_aliases_novel_id', 'character_aliases', ['novel_id'])
    op.create_index('ix_character_aliases_character_id', 'character_aliases', ['character_id'])

def downgrade():
    op.drop_index('ix_character_aliases_character_id', table_name='character_aliases')
    op.drop_index('ix_character_aliases_novel_id', table_name='character_aliases')
    op.drop_table('character_aliases')
    op.drop_table('character_profiles')
