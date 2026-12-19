"""Freeze a job's inputs and image settings so retries do not change the approved work."""
from alembic import op
import sqlalchemy as sa
revision = '0002'
down_revision = '0001'
branch_labels = None
depends_on = None

def upgrade():
    op.add_column('jobs', sa.Column('plan_snapshot', sa.Text(), nullable=True))
    op.add_column('jobs', sa.Column('voices_snapshot', sa.Text(), nullable=True))
    op.add_column('jobs', sa.Column('image_config', sa.Text(), nullable=True))
    op.add_column('jobs', sa.Column('max_images', sa.Integer(), nullable=False, server_default='100'))

def downgrade():
    with op.batch_alter_table('jobs') as batch:
        for name in ('max_images', 'image_config', 'voices_snapshot', 'plan_snapshot'):
            batch.drop_column(name)
