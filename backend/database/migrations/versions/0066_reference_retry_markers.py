"""Track the latest keyed reference retry for safe replay and recovery."""
from alembic import op
import sqlalchemy as sa

revision='0066'
down_revision='0065'
branch_labels=None
depends_on=None


def upgrade():
    op.add_column('reference_generation_jobs',sa.Column('retry_marker',sa.String(36),nullable=True))


def downgrade():
    with op.batch_alter_table('reference_generation_jobs') as batch:
        batch.drop_column('retry_marker')
