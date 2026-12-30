"""Lease safe polling of an already-submitted scene candidate."""
from alembic import op
import sqlalchemy as sa
revision='0087'
down_revision='0086'
branch_labels=None
depends_on=None

def upgrade():
    op.add_column('paid_scene_candidate_attempts',sa.Column('recovery_owner',sa.String(36)))
    op.add_column('paid_scene_candidate_attempts',sa.Column('recovery_until',sa.DateTime()))

def downgrade():
    op.drop_column('paid_scene_candidate_attempts','recovery_until')
    op.drop_column('paid_scene_candidate_attempts','recovery_owner')
