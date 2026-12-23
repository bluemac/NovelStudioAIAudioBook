"""Persist optional non-secret provider choices; environment is the fallback."""
from alembic import op
import sqlalchemy as sa

revision = '0043'
down_revision = '0042'
branch_labels = None
depends_on = None

def upgrade():
    op.create_table('provider_preferences', sa.Column('id', sa.Integer(), primary_key=True),
        sa.Column('director', sa.String(32), nullable=True), sa.Column('voice', sa.String(32), nullable=True),
        sa.Column('image', sa.String(32), nullable=True))

def downgrade(): op.drop_table('provider_preferences')
