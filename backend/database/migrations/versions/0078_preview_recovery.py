"""Persist RunPod preview inputs and a bounded retrieval lease."""
from alembic import op
import sqlalchemy as sa

revision='0078'
down_revision='0077'
branch_labels=None
depends_on=None

def upgrade():
    op.add_column('paid_voice_preview_attempts',sa.Column('request_snapshot',sa.Text(),nullable=True))
    op.add_column('paid_voice_preview_attempts',sa.Column('recovery_owner',sa.String(36),nullable=True))
    op.add_column('paid_voice_preview_attempts',sa.Column('recovery_until',sa.DateTime(),nullable=True))

def downgrade():
    op.drop_column('paid_voice_preview_attempts','recovery_until')
    op.drop_column('paid_voice_preview_attempts','recovery_owner')
    op.drop_column('paid_voice_preview_attempts','request_snapshot')
