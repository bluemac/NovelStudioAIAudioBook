"""Persist review-only paid creative proposals."""
from alembic import op
import sqlalchemy as sa
revision = '0089'
down_revision = '0088'
branch_labels = None
depends_on = None

def upgrade():
    op.create_table('paid_creative_proposals',
        sa.Column('token', sa.String(36), sa.ForeignKey('paid_director_attempts.token'), primary_key=True),
        sa.Column('scene_id', sa.String(36), nullable=False),
        sa.Column('proposal_json', sa.Text, nullable=True))

def downgrade():
    op.drop_table('paid_creative_proposals')
