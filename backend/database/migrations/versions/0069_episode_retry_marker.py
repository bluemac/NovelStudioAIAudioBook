"""Bind the most recent keyed episode retry to a durable receipt."""
from alembic import op
import sqlalchemy as sa

revision = '0069'
down_revision = '0068'
branch_labels = None
depends_on = None

def upgrade():
    op.add_column('jobs', sa.Column('retry_marker', sa.String(36), nullable=True))

def downgrade():
    with op.batch_alter_table('jobs') as batch:
        batch.drop_column('retry_marker')
