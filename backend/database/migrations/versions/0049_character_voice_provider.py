"""Store optional character voice providers and immutable job overrides."""
from alembic import op
import sqlalchemy as sa

revision = '0049'
down_revision = '0048'
branch_labels = None
depends_on = None


def upgrade():
    op.add_column('characters', sa.Column('voice_provider', sa.String(30), nullable=True))
    op.add_column('jobs', sa.Column('voice_overrides_snapshot', sa.Text(), nullable=True))


def downgrade():
    with op.batch_alter_table('jobs') as batch:
        batch.drop_column('voice_overrides_snapshot')
    with op.batch_alter_table('characters') as batch:
        batch.drop_column('voice_provider')
