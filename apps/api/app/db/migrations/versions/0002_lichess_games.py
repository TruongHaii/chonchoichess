"""Lichess games may be stored. SQLite changes a check only by copying the table, which keeps every row and every link to it."""
from alembic import op

revision = '0002'
down_revision = '0001'


def upgrade():
    with op.batch_alter_table('game', recreate='always') as batch_op:
        batch_op.drop_constraint(op.f('ck_game_source'), type_='check')
        batch_op.create_check_constraint('source', "source in ('chesscom','lichess','pgn')")


def downgrade():
    with op.batch_alter_table('game', recreate='always') as batch_op:
        batch_op.drop_constraint(op.f('ck_game_source'), type_='check')
        batch_op.create_check_constraint('source', "source in ('chesscom','pgn')")
