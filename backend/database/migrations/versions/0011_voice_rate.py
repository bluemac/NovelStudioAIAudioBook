"""Persist character speaking rates and freeze them for queued jobs."""
from alembic import op
import sqlalchemy as sa

revision = '0011'
down_revision = '0010'
branch_labels = None
depends_on = None

def upgrade():
    op.add_column('characters', sa.Column('speaking_rate', sa.Float(), nullable=False, server_default='1.0'))
    op.add_column('jobs', sa.Column('voice_rates_snapshot', sa.Text(), nullable=True))

def downgrade():
    with op.batch_alter_table('jobs') as batch: batch.drop_column('voice_rates_snapshot')
    with op.batch_alter_table('characters') as batch: batch.drop_column('speaking_rate')
