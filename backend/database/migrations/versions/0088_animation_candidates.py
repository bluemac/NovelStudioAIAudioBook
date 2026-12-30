"""Persist independently approved animation candidates and their exposure."""
from alembic import op
import sqlalchemy as sa
revision='0088'
down_revision='0087'
branch_labels=None
depends_on=None

def upgrade():
    op.create_table('paid_animation_candidate_attempts',
        sa.Column('token',sa.String(36),primary_key=True),
        sa.Column('chapter_id',sa.Integer,sa.ForeignKey('chapters.id'),nullable=False),
        sa.Column('scene_id',sa.String(36),nullable=False),
        sa.Column('plan_revision',sa.Integer,nullable=False),
        sa.Column('estimate_token',sa.String(64),nullable=False),
        sa.Column('estimate_micros',sa.Integer,nullable=False),
        sa.Column('monthly_limit_micros',sa.Integer,nullable=False),
        sa.Column('request_json',sa.Text,nullable=False),
        sa.Column('status',sa.String(30),nullable=False),
        sa.Column('remote_id',sa.String(128)),
        sa.Column('output_path',sa.Text),
        sa.Column('output_sha256',sa.String(64)),
        sa.Column('confirmed_micros',sa.Integer),
        sa.Column('recovery_owner',sa.String(36)),
        sa.Column('recovery_until',sa.DateTime()),
        sa.Column('reviewed_at',sa.DateTime()),
        sa.Column('created_at',sa.DateTime,nullable=False),
        sa.Column('updated_at',sa.DateTime,nullable=False))
    op.create_index('ix_paid_animation_candidate_attempts_chapter_id','paid_animation_candidate_attempts',['chapter_id'])

def downgrade():
    op.drop_index('ix_paid_animation_candidate_attempts_chapter_id',table_name='paid_animation_candidate_attempts')
    op.drop_table('paid_animation_candidate_attempts')
