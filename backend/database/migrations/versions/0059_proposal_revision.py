"""Protect continuity proposal review cycles from stale actions."""
from alembic import op
import sqlalchemy as sa

revision='0059'
down_revision='0058'
branch_labels=None
depends_on=None

def upgrade():
    op.add_column('continuity_proposals',sa.Column('revision',sa.Integer(),nullable=False,server_default='0'))

def downgrade():
    with op.batch_alter_table('continuity_proposals') as batch:
        batch.drop_column('revision')
