"""Allow chapter-scoped aliases; legacy aliases have unknown applicability."""
from alembic import op
import sqlalchemy as sa
revision='0033'
down_revision='0032'
branch_labels=None
depends_on=None

def upgrade():
    op.add_column('character_aliases',sa.Column('known_from',sa.Integer(),nullable=True))

def downgrade():
    with op.batch_alter_table('character_aliases') as batch:
        batch.drop_column('known_from')
