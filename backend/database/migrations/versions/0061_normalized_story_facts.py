"""Index Unicode-normalized fact comparison keys without changing story text."""
from alembic import op
import sqlalchemy as sa
from backend.text_normalization import normalize_name

revision='0061'
down_revision='0060'
branch_labels=None
depends_on=None

def upgrade():
    op.add_column('story_facts',sa.Column('normalized_subject',sa.Text(),nullable=False,server_default=''))
    op.add_column('story_facts',sa.Column('normalized_content',sa.Text(),nullable=False,server_default=''))
    connection=op.get_bind()
    rows=connection.execute(sa.text('SELECT id,subject,content FROM story_facts'))
    while batch:=rows.fetchmany(500):
        connection.execute(sa.text('UPDATE story_facts SET normalized_subject=:subject,normalized_content=:content WHERE id=:id'),
            [{'id':row.id,'subject':normalize_name(row.subject),'content':normalize_name(row.content)} for row in batch])
    op.create_index('ix_story_facts_normalized_subject','story_facts',['novel_id','category','normalized_subject'])

def downgrade():
    op.drop_index('ix_story_facts_normalized_subject',table_name='story_facts')
    with op.batch_alter_table('story_facts',table_kwargs={'sqlite_autoincrement':True}) as batch:
        batch.drop_column('normalized_content')
        batch.drop_column('normalized_subject')
