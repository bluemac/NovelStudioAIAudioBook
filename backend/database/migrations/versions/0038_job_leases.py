"""Persist worker ownership, heartbeats and attempt counts."""
from alembic import op
import sqlalchemy as sa
revision='0038'
down_revision='0037'
branch_labels=None
depends_on=None

def upgrade():
    op.add_column('jobs',sa.Column('lease_owner',sa.String(64),nullable=True))
    op.add_column('jobs',sa.Column('lease_heartbeat',sa.DateTime(),nullable=True))
    op.add_column('jobs',sa.Column('lease_expires',sa.DateTime(),nullable=True))
    op.add_column('jobs',sa.Column('attempt_count',sa.Integer(),nullable=False,server_default='0'))

def downgrade():
    with op.batch_alter_table('jobs') as batch:
        batch.drop_column('attempt_count');batch.drop_column('lease_expires');batch.drop_column('lease_heartbeat');batch.drop_column('lease_owner')
