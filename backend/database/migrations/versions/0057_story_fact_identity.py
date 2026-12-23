"""Keep new story-fact IDs from being reused after deletion."""
from alembic import op

revision='0057'
down_revision='0056'
branch_labels=None
depends_on=None

def upgrade():
    # Recreate to add SQLite AUTOINCREMENT while copying existing rows and indexes.
    with op.batch_alter_table('story_facts',recreate='always',table_kwargs={'sqlite_autoincrement':True}):
        pass

def downgrade():
    with op.batch_alter_table('story_facts',recreate='always',table_kwargs={'sqlite_autoincrement':False}):
        pass
