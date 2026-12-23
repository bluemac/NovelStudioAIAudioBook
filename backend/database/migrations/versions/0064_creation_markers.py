"""Bind newly created records to their operation key without guessing old identity."""
from alembic import op
import sqlalchemy as sa

revision='0064'
down_revision='0063'
branch_labels=None
depends_on=None


def upgrade():
    # Receipts made before this migration cannot establish whether a numeric ID
    # was deleted and reused. Their records remain unmarked and fail closed.
    op.add_column('novels',sa.Column('creation_marker',sa.String(36),nullable=True))
    op.add_column('chapters',sa.Column('creation_marker',sa.String(36),nullable=True))


def downgrade():
    with op.batch_alter_table('chapters') as batch:
        batch.drop_column('creation_marker')
    with op.batch_alter_table('novels') as batch:
        batch.drop_column('creation_marker')
