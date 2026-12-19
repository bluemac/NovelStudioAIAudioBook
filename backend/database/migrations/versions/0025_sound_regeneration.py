"""Freeze selected procedural cue recipes for retries."""
from alembic import op
import sqlalchemy as sa

revision = '0025'
down_revision = '0024'
branch_labels = None
depends_on = None

def upgrade():
    op.add_column('jobs',sa.Column('regenerated_sounds',sa.Text(),nullable=False,server_default='{}'))

def downgrade():
    with op.batch_alter_table('jobs') as batch: batch.drop_column('regenerated_sounds')
