"""Persist the music ducking ratio with each immutable job."""
from alembic import op
import sqlalchemy as sa

revision = '0026'
down_revision = '0025'
branch_labels = None
depends_on = None


def upgrade():
    op.add_column('jobs', sa.Column('ducking_ratio', sa.Float(), nullable=False, server_default='8'))


def downgrade():
    with op.batch_alter_table('jobs') as batch:
        batch.drop_column('ducking_ratio')
