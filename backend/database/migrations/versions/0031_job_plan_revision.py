"""Record the reviewed timeline revision used by newly queued jobs."""
from alembic import op
import sqlalchemy as sa
revision = '0031'
down_revision = '0030'
branch_labels = None
depends_on = None

def upgrade():
    op.add_column('jobs', sa.Column('plan_revision_snapshot', sa.Integer(), nullable=True))

def downgrade():
    with op.batch_alter_table('jobs') as batch:
        batch.drop_column('plan_revision_snapshot')
