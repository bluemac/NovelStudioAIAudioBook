"""Persist per-job scene image regeneration selections."""
from alembic import op
import sqlalchemy as sa

revision = '0009'
down_revision = '0008'
branch_labels = None
depends_on = None

def upgrade():
    op.add_column('jobs', sa.Column('regenerate_images', sa.Text(), nullable=False, server_default='[]'))

def downgrade():
    with op.batch_alter_table('jobs') as batch:
        batch.drop_column('regenerate_images')
