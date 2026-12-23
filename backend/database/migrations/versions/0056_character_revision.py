"""Protect character voice and description edits from stale saves."""
from alembic import op
import sqlalchemy as sa

revision = '0056'
down_revision = '0055'
branch_labels = None
depends_on = None

def upgrade():
    op.add_column('characters', sa.Column('revision', sa.Integer(), nullable=False, server_default='0'))

def downgrade():
    with op.batch_alter_table('characters') as batch:
        batch.drop_column('revision')
