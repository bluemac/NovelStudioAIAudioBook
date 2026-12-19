"""Persist the encoding quality selected for each job."""
from alembic import op
import sqlalchemy as sa

revision = '0014'
down_revision = '0013'
branch_labels = None
depends_on = None

def upgrade():
    op.add_column('jobs', sa.Column('render_quality', sa.String(16), nullable=False, server_default='fast'))

def downgrade():
    with op.batch_alter_table('jobs') as batch:
        batch.drop_column('render_quality')
