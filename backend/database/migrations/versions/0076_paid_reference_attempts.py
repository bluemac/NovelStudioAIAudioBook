"""Reserve and recover paid reference-sheet requests."""
from alembic import op
import sqlalchemy as sa

revision = '0076'
down_revision = '0075'
branch_labels = None
depends_on = None

def upgrade():
    op.create_table('paid_reference_attempts',
        sa.Column('job_id',sa.Integer(),sa.ForeignKey('reference_generation_jobs.id'),primary_key=True),
        sa.Column('estimate_micros',sa.Integer(),nullable=False),
        sa.Column('monthly_limit_micros',sa.Integer(),nullable=False),
        sa.Column('submission_started',sa.Integer(),server_default='0',nullable=False),
        sa.Column('remote_id',sa.String(128),nullable=True),
        sa.Column('reviewed_at',sa.DateTime(),nullable=True),
        sa.Column('created_at',sa.DateTime(),nullable=False))

def downgrade():
    op.drop_table('paid_reference_attempts')
