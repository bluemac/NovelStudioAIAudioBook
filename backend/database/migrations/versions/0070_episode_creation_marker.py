"""Bind keyed episode creation to a durable recovery receipt."""
from alembic import op
import sqlalchemy as sa

revision = '0070'
down_revision = '0069'
branch_labels = None
depends_on = None


def upgrade():
    op.add_column('jobs', sa.Column('creation_marker', sa.String(36), nullable=True))


def downgrade():
    with op.batch_alter_table('jobs') as batch:
        batch.drop_column('creation_marker')
