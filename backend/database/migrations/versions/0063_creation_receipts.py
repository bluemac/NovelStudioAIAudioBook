"""Record idempotent creation operations in the same transaction as their data."""
from alembic import op
import sqlalchemy as sa

revision='0063'
down_revision='0062'
branch_labels=None
depends_on=None


def upgrade():
    op.create_table('creation_receipts',
        sa.Column('token',sa.String(36),primary_key=True),
        sa.Column('scope',sa.String(64),nullable=False),
        sa.Column('fingerprint',sa.String(64),nullable=False),
        sa.Column('resource_ids',sa.Text(),nullable=False),
        sa.Column('created_at',sa.DateTime(),nullable=False))


def downgrade():
    op.drop_table('creation_receipts')
