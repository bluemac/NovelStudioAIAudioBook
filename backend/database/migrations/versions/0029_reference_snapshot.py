"""Snapshot chapter-valid reference images for queued jobs."""
from alembic import op
import sqlalchemy as sa
revision = '0029'
down_revision = '0028'
branch_labels = None
depends_on = None

def upgrade():
    op.add_column('jobs', sa.Column('reference_snapshot', sa.Text(), nullable=False, server_default='{}'))

def downgrade():
    with op.batch_alter_table('jobs') as batch:
        batch.drop_column('reference_snapshot')
