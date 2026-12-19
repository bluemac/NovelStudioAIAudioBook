"""Initial schema."""
from alembic import op
import sqlalchemy as sa
revision = '0001'
down_revision = None
branch_labels = None
depends_on = None
def upgrade():
    op.create_table('novels', sa.Column('id', sa.Integer(), primary_key=True), sa.Column('title', sa.String(200), nullable=False), sa.Column('style', sa.String(100), nullable=False), sa.Column('created_at', sa.DateTime(), nullable=False))
    op.create_table('chapters', sa.Column('id', sa.Integer(), primary_key=True), sa.Column('novel_id', sa.Integer(), sa.ForeignKey('novels.id'), nullable=False), sa.Column('number', sa.Integer(), nullable=False), sa.Column('title', sa.String(200), nullable=False), sa.Column('text', sa.Text(), nullable=False), sa.Column('plan', sa.Text()), sa.Column('status', sa.String(30), nullable=False))
    op.create_table('characters', sa.Column('id', sa.Integer(), primary_key=True), sa.Column('novel_id', sa.Integer(), sa.ForeignKey('novels.id'), nullable=False), sa.Column('name', sa.String(200), nullable=False), sa.Column('description', sa.Text(), nullable=False), sa.Column('voice_id', sa.String(100), nullable=False))
    op.create_table('jobs', sa.Column('id', sa.Integer(), primary_key=True), sa.Column('chapter_id', sa.Integer(), sa.ForeignKey('chapters.id'), nullable=False), sa.Column('status', sa.String(30), nullable=False), sa.Column('stage', sa.String(100), nullable=False), sa.Column('progress', sa.Integer(), nullable=False), sa.Column('error', sa.Text()), sa.Column('cancel_requested', sa.Integer(), nullable=False), sa.Column('output', sa.Text()), sa.Column('created_at', sa.DateTime(), nullable=False), sa.Column('updated_at', sa.DateTime(), nullable=False))
def downgrade():
    for name in ['jobs','characters','chapters','novels']: op.drop_table(name)
