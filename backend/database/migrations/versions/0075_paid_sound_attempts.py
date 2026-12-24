"""Durable standalone paid sound requests."""
from alembic import op
import sqlalchemy as sa

revision = '0075'
down_revision = '0074'
branch_labels = None
depends_on = None

def upgrade():
    op.create_table('paid_sound_attempts',
        sa.Column('token',sa.String(36),primary_key=True),
        sa.Column('novel_id',sa.Integer(),sa.ForeignKey('novels.id'),nullable=False),
        sa.Column('estimate_token',sa.String(64),nullable=False),
        sa.Column('estimate_micros',sa.Integer(),nullable=False),
        sa.Column('status',sa.String(30),nullable=False),
        sa.Column('sound_id',sa.Integer(),sa.ForeignKey('sound_assets.id'),nullable=True),
        sa.Column('reviewed_at',sa.DateTime(),nullable=True),
        sa.Column('created_at',sa.DateTime(),nullable=False))

def downgrade():
    op.drop_table('paid_sound_attempts')
