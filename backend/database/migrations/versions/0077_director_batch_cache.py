"""Retain validated paid Director batches for safe reuse."""
from alembic import op
import sqlalchemy as sa

revision='0077'
down_revision='0076'
branch_labels=None
depends_on=None

def upgrade():
    op.create_table('director_batch_cache',
        sa.Column('chapter_id',sa.Integer(),sa.ForeignKey('chapters.id'),primary_key=True),
        sa.Column('request_hash',sa.String(64),primary_key=True),
        sa.Column('annotations_json',sa.Text(),nullable=False),
        sa.Column('created_at',sa.DateTime(),nullable=False))

def downgrade():
    op.drop_table('director_batch_cache')
