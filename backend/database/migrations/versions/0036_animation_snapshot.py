"""Snapshot optional local animation configuration and approved allocation."""
from alembic import op
import sqlalchemy as sa
revision='0036'
down_revision='0035'
branch_labels=None
depends_on=None

def upgrade(): op.add_column('jobs', sa.Column('animation_snapshot', sa.Text(), nullable=True))
def downgrade():
    with op.batch_alter_table('jobs') as batch: batch.drop_column('animation_snapshot')
