"""Persist user-entered, non-binding cost-planning rates."""
from alembic import op
import sqlalchemy as sa
revision='0046'
down_revision='0045'
branch_labels=None
depends_on=None

def upgrade():
    op.create_table('planning_rates', sa.Column('id',sa.Integer(),primary_key=True),
                    sa.Column('rates_json',sa.Text(),nullable=False,server_default='{}'))

def downgrade(): op.drop_table('planning_rates')
