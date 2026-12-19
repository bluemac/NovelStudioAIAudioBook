"""Persist video dimensions with each job."""
from alembic import op
import sqlalchemy as sa
revision = '0003'
down_revision = '0002'
branch_labels = None
depends_on = None

def upgrade():
    op.add_column('jobs', sa.Column('resolution', sa.String(16), nullable=False, server_default='preview'))
    op.add_column('jobs', sa.Column('aspect_ratio', sa.String(8), nullable=False, server_default='16:9'))

def downgrade():
    with op.batch_alter_table('jobs') as batch:
        batch.drop_column('aspect_ratio')
        batch.drop_column('resolution')
