"""Persist paid standalone scene-image intents without exposing credentials."""
from alembic import op
import sqlalchemy as sa
revision='0086'
down_revision='0085'
branch_labels=None
depends_on=None

def upgrade():
    op.create_table('paid_scene_candidate_attempts',
        sa.Column('token',sa.String(36),primary_key=True),
        sa.Column('chapter_id',sa.Integer,sa.ForeignKey('chapters.id'),nullable=False),
        sa.Column('scene_id',sa.String(36),nullable=False),
        sa.Column('plan_revision',sa.Integer,nullable=False),
        sa.Column('provider',sa.String(30),nullable=False),
        sa.Column('estimate_token',sa.String(64),nullable=False),
        sa.Column('estimate_micros',sa.Integer,nullable=False),
        sa.Column('monthly_limit_micros',sa.Integer,nullable=False),
        sa.Column('request_json',sa.Text,nullable=False),
        sa.Column('status',sa.String(30),nullable=False),
        sa.Column('remote_id',sa.String(128)),
        sa.Column('asset_id',sa.Integer,sa.ForeignKey('image_assets.id')),
        sa.Column('reviewed_at',sa.DateTime),
        sa.Column('created_at',sa.DateTime,nullable=False))
    op.create_index('ix_paid_scene_candidate_attempts_chapter_id','paid_scene_candidate_attempts',['chapter_id'])

def downgrade():
    op.drop_index('ix_paid_scene_candidate_attempts_chapter_id',table_name='paid_scene_candidate_attempts')
    op.drop_table('paid_scene_candidate_attempts')
