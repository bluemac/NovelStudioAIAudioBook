"""Record remote preview IDs for provider-side recovery."""
from alembic import op
import sqlalchemy as sa

revision = '0074'
down_revision = '0073'
branch_labels = None
depends_on = None

def upgrade():
    op.add_column('paid_voice_preview_attempts', sa.Column('remote_id', sa.String(128), nullable=True))

def downgrade():
    with op.batch_alter_table('paid_voice_preview_attempts') as batch:
        batch.drop_column('remote_id')
