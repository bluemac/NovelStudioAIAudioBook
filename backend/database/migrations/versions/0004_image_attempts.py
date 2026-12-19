"""Record conservative image-generation reservations across retries."""
from alembic import op
import sqlalchemy as sa
revision = '0004'
down_revision = '0003'
branch_labels = None
depends_on = None

def upgrade():
    op.add_column('jobs', sa.Column('images_attempted', sa.Integer(), nullable=False, server_default='0'))

def downgrade():
    with op.batch_alter_table('jobs') as batch:
        batch.drop_column('images_attempted')
