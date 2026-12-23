"""Keep new alias, reference and review IDs from being reused after deletion."""
from alembic import op

revision='0058'
down_revision='0057'
branch_labels=None
depends_on=None

def upgrade():
    for table in ('character_aliases','character_reference_items','overlap_decisions'):
        with op.batch_alter_table(table,recreate='always',table_kwargs={'sqlite_autoincrement':True}):
            pass

def downgrade():
    for table in ('overlap_decisions','character_reference_items','character_aliases'):
        with op.batch_alter_table(table,recreate='always',table_kwargs={'sqlite_autoincrement':False}):
            pass
