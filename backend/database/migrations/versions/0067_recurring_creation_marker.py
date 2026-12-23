"""Bind keyed recurring-series creation to durable receipts."""
from alembic import op
import sqlalchemy as sa

revision = '0067'
down_revision = '0066'
branch_labels = None
depends_on = None

def upgrade():
    op.add_column('recurring_series', sa.Column('creation_marker', sa.String(36), nullable=True))

def downgrade():
    with op.batch_alter_table('recurring_series') as batch:
        batch.drop_column('creation_marker')
