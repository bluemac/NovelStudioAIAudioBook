"""Record local sound source and procedural generation settings."""
from alembic import op
import sqlalchemy as sa

revision = '0024'
down_revision = '0023'
branch_labels = None
depends_on = None

def upgrade():
    op.add_column('sound_assets',sa.Column('source_type',sa.String(20),nullable=False,server_default='uploaded'))
    op.add_column('sound_assets',sa.Column('generation_json',sa.Text(),nullable=True))

def downgrade():
    with op.batch_alter_table('sound_assets') as batch:
        batch.drop_column('generation_json')
        batch.drop_column('source_type')
