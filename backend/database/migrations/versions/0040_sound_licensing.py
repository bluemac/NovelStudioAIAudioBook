"""Record user-supplied sound provenance and snapshot it for each job."""
from alembic import op
import sqlalchemy as sa

revision = '0040'
down_revision = '0039'
branch_labels = None
depends_on = None

def upgrade():
    for name, length in [('creator', 200), ('source_description', 500), ('license_description', 500), ('attribution', 1000)]:
        op.add_column('sound_assets', sa.Column(name, sa.String(length), nullable=False, server_default=''))
    op.add_column('jobs', sa.Column('sound_metadata_snapshot', sa.Text(), nullable=False, server_default='{}'))
    op.add_column('novels', sa.Column('music_metadata', sa.Text(), nullable=False, server_default='{}'))
    op.add_column('jobs', sa.Column('music_metadata_snapshot', sa.Text(), nullable=False, server_default='{}'))

def downgrade():
    with op.batch_alter_table('jobs') as batch:
        batch.drop_column('music_metadata_snapshot')
        batch.drop_column('sound_metadata_snapshot')
    with op.batch_alter_table('novels') as batch:
        batch.drop_column('music_metadata')
    with op.batch_alter_table('sound_assets') as batch:
        for name in ('attribution', 'license_description', 'source_description', 'creator'):
            batch.drop_column(name)
