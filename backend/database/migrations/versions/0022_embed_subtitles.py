"""Store the option to mux a selectable subtitle track."""
from alembic import op
import sqlalchemy as sa

revision = '0022'
down_revision = '0021'
branch_labels = None
depends_on = None

def upgrade():
    op.add_column('jobs', sa.Column('embed_subtitles', sa.Integer(), nullable=False, server_default='0'))

def downgrade():
    with op.batch_alter_table('jobs') as batch: batch.drop_column('embed_subtitles')
