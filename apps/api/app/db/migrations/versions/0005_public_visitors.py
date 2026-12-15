"""Milestone 5: visitors of the public site, their PGN games, and practice per visitor. The owner's rows become "local"."""
from alembic import op
import sqlalchemy as sa

revision = '0005'
down_revision = '0004'


def upgrade():
    op.create_table('visitor',
    sa.Column('profile', sa.String(), nullable=False),
    sa.Column('first_seen', sa.Integer(), nullable=False),
    sa.Column('last_seen', sa.Integer(), nullable=False),
    sa.PrimaryKeyConstraint('profile', name=op.f('pk_visitor'))
    )
    with op.batch_alter_table('visitor', schema=None) as batch_op:
        batch_op.create_index(batch_op.f('ix_visitor_last_seen'), ['last_seen'], unique=False)

    op.create_table('visitor_game',
    sa.Column('profile', sa.String(), nullable=False),
    sa.Column('game_id', sa.String(), nullable=False),
    sa.Column('created_at', sa.Integer(), nullable=False),
    sa.ForeignKeyConstraint(['game_id'], ['game.id'], name=op.f('fk_visitor_game_game_id'), ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('profile', 'game_id', name=op.f('pk_visitor_game'))
    )
    with op.batch_alter_table('visitor_game', schema=None) as batch_op:
        batch_op.create_index(batch_op.f('ix_visitor_game_game_id'), ['game_id'], unique=False)

    with op.batch_alter_table('training_item', schema=None) as batch_op:
        batch_op.add_column(sa.Column('profile', sa.String(), server_default='local', nullable=False))
        batch_op.drop_constraint('uq_training_item_run_id_ply', type_='unique')
        batch_op.create_unique_constraint(batch_op.f('uq_training_item_profile_run_id_ply'), ['profile', 'run_id', 'ply'])


def downgrade():
    with op.batch_alter_table('training_item', schema=None) as batch_op:
        batch_op.drop_constraint(batch_op.f('uq_training_item_profile_run_id_ply'), type_='unique')
        batch_op.create_unique_constraint('uq_training_item_run_id_ply', ['run_id', 'ply'])
        batch_op.drop_column('profile')
    with op.batch_alter_table('visitor_game', schema=None) as batch_op:
        batch_op.drop_index(batch_op.f('ix_visitor_game_game_id'))
    op.drop_table('visitor_game')
    with op.batch_alter_table('visitor', schema=None) as batch_op:
        batch_op.drop_index(batch_op.f('ix_visitor_last_seen'))
    op.drop_table('visitor')
