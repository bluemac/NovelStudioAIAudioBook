"""Persist narrator gain for reproducible episode renders."""
from alembic import op
import sqlalchemy as sa

revision = '0012'
down_revision = '0011'
branch_labels = None
depends_on = None

def upgrade():
    op.add_column('jobs', sa.Column('narrator_volume', sa.Float(), nullable=False, server_default='1.0'))

def downgrade():
    with op.batch_alter_table('jobs') as batch: batch.drop_column('narrator_volume')
