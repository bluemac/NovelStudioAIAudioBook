"""Add multi-image character references and preserve the legacy selection."""
from alembic import op
import sqlalchemy as sa

revision = '0019'
down_revision = '0018'
branch_labels = None
depends_on = None

def upgrade():
    op.create_table('character_reference_items',
        sa.Column('id', sa.Integer(), primary_key=True),
        sa.Column('character_id', sa.Integer(), sa.ForeignKey('characters.id'), nullable=False),
        sa.Column('image_asset_id', sa.Integer(), sa.ForeignKey('image_assets.id'), nullable=False),
        sa.Column('label', sa.String(200), nullable=False, server_default=''),
        sa.Column('angle', sa.String(100), nullable=False, server_default=''),
        sa.Column('expression', sa.String(100), nullable=False, server_default=''),
        sa.Column('pose', sa.String(100), nullable=False, server_default=''),
        sa.Column('approved', sa.Integer(), nullable=False, server_default='0'),
        sa.Column('start_chapter', sa.Integer()), sa.Column('end_chapter', sa.Integer()),
        sa.Column('created_at', sa.DateTime(), nullable=False),
        sa.UniqueConstraint('character_id', 'image_asset_id', name='uq_character_reference_item'))
    op.create_index('ix_character_reference_items_character_id', 'character_reference_items', ['character_id'])
    op.execute("INSERT INTO character_reference_items (character_id,image_asset_id,label,approved,created_at) SELECT character_id,image_asset_id,'Legacy reference',1,CURRENT_TIMESTAMP FROM character_references")

def downgrade():
    op.drop_index('ix_character_reference_items_character_id', table_name='character_reference_items')
    op.drop_table('character_reference_items')
