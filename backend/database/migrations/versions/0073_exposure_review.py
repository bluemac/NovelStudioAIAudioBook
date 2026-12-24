"""Keep manual review separate from provider-confirmed charges."""
from alembic import op
import sqlalchemy as sa

revision='0073'
down_revision='0072'
branch_labels=None
depends_on=None

TABLES=('usage_reservations','provider_attempts','paid_voice_preview_attempts','paid_director_attempts')

def upgrade():
    for table in TABLES: op.add_column(table,sa.Column('reviewed_at',sa.DateTime(),nullable=True))

def downgrade():
    for table in reversed(TABLES):
        with op.batch_alter_table(table) as batch: batch.drop_column('reviewed_at')
