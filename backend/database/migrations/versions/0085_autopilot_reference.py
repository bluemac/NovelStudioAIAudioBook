"""Distinguish an Autopilot selection from manual character-reference approval."""
from alembic import op
import sqlalchemy as sa
revision='0085'
down_revision='0084'
branch_labels=None
depends_on=None

def upgrade():
    op.add_column('character_reference_items',sa.Column('autopilot_authorized',sa.Integer(),nullable=False,server_default='0'))

def downgrade():
    op.drop_column('character_reference_items','autopilot_authorized')
