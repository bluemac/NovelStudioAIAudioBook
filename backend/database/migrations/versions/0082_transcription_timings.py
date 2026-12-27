"""Store transcription segment timestamps for reviewable dialogue matching."""
from alembic import op
import sqlalchemy as sa
revision='0082'
down_revision='0081'
branch_labels=None
depends_on=None

def upgrade():
    op.add_column('video_transcriptions',sa.Column('timings_json',sa.Text(),nullable=True))

def downgrade():
    op.drop_column('video_transcriptions','timings_json')
