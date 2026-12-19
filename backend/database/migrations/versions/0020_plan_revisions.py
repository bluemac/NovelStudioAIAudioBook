"""Add optimistic plan revisions; preserve existing plans as version zero."""
from alembic import op
import sqlalchemy as sa

revision = '0020'
down_revision = '0019'
branch_labels = None
depends_on = None

def upgrade():
    op.add_column('chapters', sa.Column('plan_revision', sa.Integer(), nullable=False, server_default='0'))
    op.create_table('plan_revisions', sa.Column('id', sa.Integer(), primary_key=True),
        sa.Column('chapter_id', sa.Integer(), sa.ForeignKey('chapters.id'), nullable=False),
        sa.Column('version', sa.Integer(), nullable=False), sa.Column('plan_json', sa.Text(), nullable=False),
        sa.Column('created_at', sa.DateTime(), nullable=False),
        sa.UniqueConstraint('chapter_id', 'version', name='uq_plan_revision_version'))
    op.create_index('ix_plan_revisions_chapter_id', 'plan_revisions', ['chapter_id'])
    op.execute('INSERT INTO plan_revisions (chapter_id, version, plan_json, created_at) SELECT id, 0, plan, CURRENT_TIMESTAMP FROM chapters WHERE plan IS NOT NULL')

def downgrade():
    op.drop_index('ix_plan_revisions_chapter_id', table_name='plan_revisions')
    op.drop_table('plan_revisions')
    with op.batch_alter_table('chapters') as batch: batch.drop_column('plan_revision')
