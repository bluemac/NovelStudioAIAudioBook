"""Add integrity metadata for newly queued illustration snapshots."""
from alembic import op
import sqlalchemy as sa

revision = '0050'
down_revision = '0049'
branch_labels = None
depends_on = None


def upgrade():
    op.add_column('jobs', sa.Column('image_hashes_snapshot', sa.Text(), nullable=True))


def downgrade():
    with op.batch_alter_table('jobs') as batch:
        batch.drop_column('image_hashes_snapshot')
