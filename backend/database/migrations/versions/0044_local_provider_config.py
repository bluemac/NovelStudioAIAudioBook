"""Save non-secret local endpoint and model configuration."""
from alembic import op
import sqlalchemy as sa
revision='0044'
down_revision='0043'
branch_labels=None
depends_on=None

def upgrade():
    op.add_column('provider_preferences', sa.Column('local_config', sa.Text(), nullable=False, server_default='{}'))

def downgrade():
    with op.batch_alter_table('provider_preferences') as batch: batch.drop_column('local_config')
