"""Record provider-reported standalone preview charges."""
from alembic import op
import sqlalchemy as sa

revision='0079'
down_revision='0078'
branch_labels=None
depends_on=None

def upgrade():
    op.add_column('paid_voice_preview_attempts',sa.Column('confirmed_micros',sa.Integer(),nullable=True))
    op.add_column('paid_voice_preview_attempts',sa.Column('confirmed_at',sa.DateTime(),nullable=True))

def downgrade():
    op.drop_column('paid_voice_preview_attempts','confirmed_at')
    op.drop_column('paid_voice_preview_attempts','confirmed_micros')
