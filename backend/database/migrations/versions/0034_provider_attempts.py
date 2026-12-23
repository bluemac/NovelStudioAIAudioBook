"""Durable provider attempts and approved estimate identity."""
from alembic import op
import sqlalchemy as sa
revision='0034'
down_revision='0033'
branch_labels=None
depends_on=None

def upgrade():
    op.add_column('jobs',sa.Column('approved_estimate_token',sa.String(64),nullable=True))
    op.create_table('provider_attempts',
        sa.Column('id',sa.Integer(),primary_key=True),
        sa.Column('job_id',sa.Integer(),sa.ForeignKey('jobs.id'),nullable=False),
        sa.Column('legacy_reservation_id',sa.Integer(),sa.ForeignKey('usage_reservations.id'),nullable=True,unique=True),
        sa.Column('provider',sa.String(40),nullable=False),sa.Column('category',sa.String(20),nullable=False),
        sa.Column('item_key',sa.String(128),nullable=False),sa.Column('request_hash',sa.String(64),nullable=False),
        sa.Column('estimate_micros',sa.Integer(),nullable=False),sa.Column('reserved_micros',sa.Integer(),nullable=False),
        sa.Column('confirmed_micros',sa.Integer(),nullable=True),sa.Column('status',sa.String(32),nullable=False),
        sa.Column('remote_id',sa.String(128),nullable=True),sa.Column('evidence_kind',sa.String(32),nullable=True),
        sa.Column('evidence_reference',sa.String(128),nullable=True),sa.Column('created_at',sa.DateTime(),nullable=False),
        sa.Column('updated_at',sa.DateTime(),nullable=False),sa.UniqueConstraint('job_id','category','item_key',name='uq_provider_attempt_item'))
    op.create_index('ix_provider_attempts_job_id','provider_attempts',['job_id'])
    op.create_index('ix_provider_attempts_created_at','provider_attempts',['created_at'])
    # Existing Runpod intent and reservation identity is preserved; no charges are inferred.
    op.execute("""INSERT INTO provider_attempts
        (job_id,legacy_reservation_id,provider,category,item_key,request_hash,estimate_micros,reserved_micros,status,remote_id,created_at,updated_at)
        SELECT r.job_id,r.reservation_id,'runpod','image',r.cache_key,r.cache_key,u.amount_micros,u.amount_micros,
        CASE WHEN r.remote_id IS NULL THEN 'uncertain' ELSE 'submitted' END,r.remote_id,r.created_at,r.created_at
        FROM remote_image_requests r JOIN usage_reservations u ON u.id=r.reservation_id""")

def downgrade():
    op.drop_index('ix_provider_attempts_created_at',table_name='provider_attempts')
    op.drop_index('ix_provider_attempts_job_id',table_name='provider_attempts')
    op.drop_table('provider_attempts')
    with op.batch_alter_table('jobs') as batch: batch.drop_column('approved_estimate_token')
