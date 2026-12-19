"""Store user-authorized sound effects and freeze job references."""
from alembic import op
import sqlalchemy as sa

revision = '0010'
down_revision = '0009'
branch_labels = None
depends_on = None

def upgrade():
    op.add_column('jobs', sa.Column('sound_snapshot', sa.Text(), nullable=False, server_default='{}'))
    op.create_table('sound_assets',
        sa.Column('id', sa.Integer(), primary_key=True),
        sa.Column('novel_id', sa.Integer(), sa.ForeignKey('novels.id'), nullable=False),
        sa.Column('name', sa.String(200), nullable=False),
        sa.Column('path', sa.Text(), nullable=False),
        sa.Column('created_at', sa.DateTime(), nullable=False))
    op.create_index('ix_sound_assets_novel_id', 'sound_assets', ['novel_id'])

def downgrade():
    op.drop_index('ix_sound_assets_novel_id', table_name='sound_assets')
    op.drop_table('sound_assets')
    with op.batch_alter_table('jobs') as batch: batch.drop_column('sound_snapshot')
