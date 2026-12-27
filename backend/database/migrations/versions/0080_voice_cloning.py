"""Record approved voice cloning requests without storing samples."""
from alembic import op
import sqlalchemy as sa

revision='0080'
down_revision='0079'
branch_labels=None
depends_on=None

def upgrade():
    op.create_table('voice_clone_attempts',
        sa.Column('token',sa.String(36),primary_key=True),
        sa.Column('character_id',sa.Integer(),sa.ForeignKey('characters.id'),nullable=False),
        sa.Column('fingerprint',sa.String(64),nullable=False),
        sa.Column('estimate_micros',sa.Integer(),nullable=False),
        sa.Column('status',sa.String(30),nullable=False),
        sa.Column('voice_id',sa.String(88),nullable=True),
        sa.Column('reviewed_at',sa.DateTime(),nullable=True),
        sa.Column('created_at',sa.DateTime(),nullable=False))
    op.create_index('ix_voice_clone_attempts_character_id','voice_clone_attempts',['character_id'])

def downgrade():
    op.drop_index('ix_voice_clone_attempts_character_id',table_name='voice_clone_attempts')
    op.drop_table('voice_clone_attempts')
