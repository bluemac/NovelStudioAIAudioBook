"""Persist optional local animation and lip-sync provider choices."""
from alembic import op
import sqlalchemy as sa
revision='0045'
down_revision='0044'
branch_labels=None
depends_on=None

def upgrade():
    op.add_column('provider_preferences', sa.Column('video', sa.String(32), nullable=True))
    op.add_column('provider_preferences', sa.Column('lip_sync', sa.String(32), nullable=True))

def downgrade():
    with op.batch_alter_table('provider_preferences') as batch:
        batch.drop_column('lip_sync'); batch.drop_column('video')
