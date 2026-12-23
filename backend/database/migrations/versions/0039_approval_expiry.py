"""Persist optional production approval expiration in UTC."""
from alembic import op
import sqlalchemy as sa
revision='0039'
down_revision='0038'
branch_labels=None
depends_on=None

def upgrade(): op.add_column('jobs',sa.Column('approval_expires_at',sa.DateTime(),nullable=True))
def downgrade():
    with op.batch_alter_table('jobs') as batch: batch.drop_column('approval_expires_at')
