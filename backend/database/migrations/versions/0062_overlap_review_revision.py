"""Track each overlap review mutation for stale editor protection."""
from alembic import op
import sqlalchemy as sa

revision = '0062'
down_revision = '0061'
branch_labels = None
depends_on = None


def upgrade():
    op.add_column('overlap_decisions', sa.Column('revision', sa.Integer(), nullable=False, server_default='0'))


def downgrade():
    with op.batch_alter_table('overlap_decisions', table_kwargs={'sqlite_autoincrement': True}) as batch:
        batch.drop_column('revision')
