"""Persist optional cast review results and retained local audio."""
from alembic import op
import sqlalchemy as sa
revision='0083'
down_revision='0082'
branch_labels=None
depends_on=None

def upgrade():
    op.add_column('video_transcriptions',sa.Column('purpose',sa.String(20),nullable=False,server_default='transcript'))
    op.add_column('video_transcriptions',sa.Column('cast_audio_path',sa.Text(),nullable=True))
    op.add_column('video_transcriptions',sa.Column('cast_groups_json',sa.Text(),nullable=True))
    op.add_column('video_transcriptions',sa.Column('cast_assignments_json',sa.Text(),nullable=True))

def downgrade():
    for name in ('cast_assignments_json','cast_groups_json','cast_audio_path','purpose'):op.drop_column('video_transcriptions',name)
