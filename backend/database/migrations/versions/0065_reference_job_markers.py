"""Bind keyed reference-sheet jobs to their creation receipts."""
from alembic import op
import sqlalchemy as sa

revision='0065'
down_revision='0064'
branch_labels=None
depends_on=None


def upgrade():
    op.add_column('reference_generation_jobs',sa.Column('creation_marker',sa.String(36),nullable=True))


def downgrade():
    with op.batch_alter_table('reference_generation_jobs') as batch:
        batch.drop_column('creation_marker')
