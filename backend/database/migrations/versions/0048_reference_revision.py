"""Track character-reference revisions for optimistic editing."""
from alembic import op
import sqlalchemy as sa

revision = '0048'
down_revision = '0047'
branch_labels = None
depends_on = None


def upgrade():
    op.add_column('character_reference_items', sa.Column('revision', sa.Integer(), nullable=False, server_default='0'))


def downgrade():
    with op.batch_alter_table('character_reference_items') as batch:
        batch.drop_column('revision')
