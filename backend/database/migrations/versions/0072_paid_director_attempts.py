"""Record approved paid Director analysis before any request."""
from alembic import op
import sqlalchemy as sa

revision='0072'
down_revision='0071'
branch_labels=None
depends_on=None

def upgrade():
    op.create_table('paid_director_attempts',
        sa.Column('token',sa.String(36),primary_key=True),
        sa.Column('chapter_id',sa.Integer(),sa.ForeignKey('chapters.id'),nullable=False),
        sa.Column('estimate_token',sa.String(64),nullable=False),
        sa.Column('estimate_micros',sa.Integer(),nullable=False),
        sa.Column('plan_revision',sa.Integer(),nullable=False),
        sa.Column('status',sa.String(30),nullable=False),
        sa.Column('created_at',sa.DateTime(),nullable=False))

def downgrade():
    op.drop_table('paid_director_attempts')
