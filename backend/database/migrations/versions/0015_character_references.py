"""Keep one approved local reference illustration per character."""
from alembic import op
import sqlalchemy as sa

revision = '0015'
down_revision = '0014'
branch_labels = None
depends_on = None

def upgrade():
    op.create_table('character_references',
        sa.Column('character_id', sa.Integer(), sa.ForeignKey('characters.id'), primary_key=True),
        sa.Column('image_asset_id', sa.Integer(), sa.ForeignKey('image_assets.id'), nullable=False))

def downgrade():
    op.drop_table('character_references')
