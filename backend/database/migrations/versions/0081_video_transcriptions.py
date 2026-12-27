"""Persist local video transcription jobs and their reviewed text."""
from alembic import op
import sqlalchemy as sa
revision='0081'
down_revision='0080'
branch_labels=None
depends_on=None

def upgrade():
    op.create_table('video_transcriptions',sa.Column('id',sa.Integer(),primary_key=True),
        sa.Column('novel_id',sa.Integer(),sa.ForeignKey('novels.id'),nullable=False),
        sa.Column('filename',sa.String(200),nullable=False),sa.Column('source_path',sa.Text(),nullable=True),
        sa.Column('status',sa.String(20),nullable=False),sa.Column('transcript',sa.Text(),nullable=True),
        sa.Column('error',sa.Text(),nullable=True),sa.Column('created_at',sa.DateTime(),nullable=False))
    op.create_index('ix_video_transcriptions_novel_id','video_transcriptions',['novel_id'])

def downgrade():
    op.drop_index('ix_video_transcriptions_novel_id',table_name='video_transcriptions')
    op.drop_table('video_transcriptions')
