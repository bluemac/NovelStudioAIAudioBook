"""Track alias revisions for optimistic chapter-scoped edits."""
from alembic import op
import sqlalchemy as sa

revision = '0053'
down_revision = '0052'
branch_labels = None
depends_on = None


def upgrade():
    op.add_column('character_aliases', sa.Column('revision', sa.Integer(), nullable=False, server_default='0'))


def downgrade():
    with op.batch_alter_table('character_aliases') as batch:
        batch.drop_column('revision')
