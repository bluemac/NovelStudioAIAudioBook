"""Add integrity metadata for newly queued audio asset snapshots."""
from alembic import op
import sqlalchemy as sa

revision = '0051'
down_revision = '0050'
branch_labels = None
depends_on = None


def upgrade():
    op.add_column('jobs', sa.Column('audio_hashes_snapshot', sa.Text(), nullable=True))


def downgrade():
    with op.batch_alter_table('jobs') as batch:
        batch.drop_column('audio_hashes_snapshot')
