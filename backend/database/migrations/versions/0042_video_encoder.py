"""Freeze the selected encoder on each job; old jobs retain CPU encoding."""
from alembic import op
import sqlalchemy as sa

revision = '0042'
down_revision = '0041'
branch_labels = None
depends_on = None

def upgrade():
    op.add_column('jobs', sa.Column('video_encoder', sa.String(32), nullable=False, server_default='libx264'))

def downgrade():
    with op.batch_alter_table('jobs') as batch: batch.drop_column('video_encoder')
