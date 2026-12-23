"""Track recurring-series revisions for stale control requests."""
from alembic import op
import sqlalchemy as sa

revision = '0068'
down_revision = '0067'
branch_labels = None
depends_on = None

def upgrade():
    op.add_column('recurring_series', sa.Column('revision', sa.Integer(), nullable=False, server_default='1'))

def downgrade():
    with op.batch_alter_table('recurring_series') as batch:
        batch.drop_column('revision')
