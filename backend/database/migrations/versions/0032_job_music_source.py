"""Snapshot the episode-wide music source for queued jobs."""
from alembic import op
import sqlalchemy as sa
revision = '0032'
down_revision = '0031'
branch_labels = None
depends_on = None

def upgrade():
    op.add_column('jobs', sa.Column('music_source', sa.String(20), nullable=False, server_default='novel'))

def downgrade():
    with op.batch_alter_table('jobs') as batch:
        batch.drop_column('music_source')
