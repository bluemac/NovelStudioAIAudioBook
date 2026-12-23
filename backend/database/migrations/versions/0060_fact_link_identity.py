"""Keep recreated story-fact links distinct from deleted links."""
from alembic import op

revision='0060'
down_revision='0059'
branch_labels=None
depends_on=None

def upgrade():
    with op.batch_alter_table('story_fact_entities',recreate='always',table_kwargs={'sqlite_autoincrement':True}):
        pass

def downgrade():
    with op.batch_alter_table('story_fact_entities',recreate='always',table_kwargs={'sqlite_autoincrement':False}):
        pass
