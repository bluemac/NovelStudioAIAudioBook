"""Attach licensed background music and freeze its use in each job."""
from alembic import op
import sqlalchemy as sa
revision = '0005'
down_revision = '0004'
branch_labels = None
depends_on = None

def upgrade():
    op.add_column('novels', sa.Column('music_path', sa.Text(), nullable=True))
    op.add_column('jobs', sa.Column('music_path', sa.Text(), nullable=True))
    op.add_column('jobs', sa.Column('music_volume', sa.Float(), nullable=False, server_default='0.15'))

def downgrade():
    with op.batch_alter_table('jobs') as batch:
        batch.drop_column('music_volume'); batch.drop_column('music_path')
    with op.batch_alter_table('novels') as batch:
        batch.drop_column('music_path')
