"""Store reusable local illustrations and freeze job references."""
from alembic import op
import sqlalchemy as sa

revision = '0013'
down_revision = '0012'
branch_labels = None
depends_on = None

def upgrade():
    op.add_column('jobs', sa.Column('image_assets_snapshot', sa.Text(), nullable=False, server_default='{}'))
    op.create_table('image_assets',
        sa.Column('id', sa.Integer(), primary_key=True),
        sa.Column('novel_id', sa.Integer(), sa.ForeignKey('novels.id'), nullable=False),
        sa.Column('name', sa.String(200), nullable=False),
        sa.Column('path', sa.Text(), nullable=False),
        sa.Column('created_at', sa.DateTime(), nullable=False))
    op.create_index('ix_image_assets_novel_id', 'image_assets', ['novel_id'])

def downgrade():
    op.drop_index('ix_image_assets_novel_id', table_name='image_assets')
    op.drop_table('image_assets')
    with op.batch_alter_table('jobs') as batch: batch.drop_column('image_assets_snapshot')
