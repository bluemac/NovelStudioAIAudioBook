"""Preserve settings edits across concurrent local sessions."""
from alembic import op
import sqlalchemy as sa

revision = '0055'
down_revision = '0054'
branch_labels = None
depends_on = None

def upgrade():
    for table in ('provider_preferences', 'planning_rates'):
        op.add_column(table, sa.Column('revision', sa.Integer(), nullable=False, server_default='0'))

def downgrade():
    for table in ('planning_rates', 'provider_preferences'):
        with op.batch_alter_table(table) as batch:
            batch.drop_column('revision')
