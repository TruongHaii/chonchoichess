"""Coach threads and messages, practice items and attempts of milestone 4. New tables only, nothing existing changes."""
from alembic import op
import sqlalchemy as sa

revision = '0004'
down_revision = '0003'


def upgrade():
    op.create_table('coach_thread',
    sa.Column('id', sa.String(), nullable=False),
    sa.Column('profile', sa.String(), nullable=False),
    sa.Column('scope', sa.String(), nullable=False),
    sa.Column('player_id', sa.Integer(), nullable=True),
    sa.Column('game_id', sa.String(), nullable=True),
    sa.Column('created_at', sa.Integer(), nullable=False),
    sa.Column('updated_at', sa.Integer(), nullable=False),
    sa.CheckConstraint("scope in ('game','player')", name=op.f('ck_coach_thread_scope')),
    sa.ForeignKeyConstraint(['game_id'], ['game.id'], name=op.f('fk_coach_thread_game_id'), ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['player_id'], ['player.id'], name=op.f('fk_coach_thread_player_id'), ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_coach_thread'))
    )
    with op.batch_alter_table('coach_thread', schema=None) as batch_op:
        batch_op.create_index(batch_op.f('ix_coach_thread_game_id'), ['game_id'], unique=False)
        batch_op.create_index(batch_op.f('ix_coach_thread_player_id'), ['player_id'], unique=False)

    op.create_table('coach_message',
    sa.Column('id', sa.String(), nullable=False),
    sa.Column('thread_id', sa.String(), nullable=False),
    sa.Column('run_id', sa.String(), nullable=True),
    sa.Column('ply', sa.Integer(), nullable=True),
    sa.Column('kind', sa.String(), nullable=False),
    sa.Column('language', sa.String(), nullable=False),
    sa.Column('level', sa.String(), nullable=False),
    sa.Column('question', sa.String(), nullable=False),
    sa.Column('status', sa.String(), nullable=False),
    sa.Column('answer_json', sa.JSON(), nullable=True),
    sa.Column('evidence_json', sa.JSON(), nullable=True),
    sa.Column('validation', sa.String(), nullable=True),
    sa.Column('problems_json', sa.JSON(), nullable=False),
    sa.Column('provider', sa.String(), nullable=True),
    sa.Column('model', sa.String(), nullable=True),
    sa.Column('error_code', sa.String(), nullable=True),
    sa.Column('created_at', sa.Integer(), nullable=False),
    sa.Column('finished_at', sa.Integer(), nullable=True),
    sa.Column('seconds', sa.Double(), nullable=True),
    sa.CheckConstraint("kind in ('move','best','game','question','plan','practice')", name=op.f('ck_coach_message_kind')),
    sa.CheckConstraint("status in ('queued','running','completed','failed','cancelled')", name=op.f('ck_coach_message_status')),
    sa.ForeignKeyConstraint(['run_id'], ['analysis_run.id'], name=op.f('fk_coach_message_run_id'), ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['thread_id'], ['coach_thread.id'], name=op.f('fk_coach_message_thread_id'), ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_coach_message'))
    )
    with op.batch_alter_table('coach_message', schema=None) as batch_op:
        batch_op.create_index(batch_op.f('ix_coach_message_thread_id_created_at'), ['thread_id', 'created_at'], unique=False)

    op.create_table('training_item',
    sa.Column('id', sa.String(), nullable=False),
    sa.Column('player_id', sa.Integer(), nullable=False),
    sa.Column('game_id', sa.String(), nullable=False),
    sa.Column('run_id', sa.String(), nullable=False),
    sa.Column('ply', sa.Integer(), nullable=False),
    sa.Column('fen', sa.String(), nullable=False),
    sa.Column('side', sa.String(), nullable=False),
    sa.Column('played_uci', sa.String(), nullable=False),
    sa.Column('solutions_json', sa.JSON(), nullable=False),
    sa.Column('best_chance', sa.Double(), nullable=False),
    sa.Column('margin', sa.Double(), nullable=False),
    sa.Column('motifs_json', sa.JSON(), nullable=False),
    sa.Column('state', sa.String(), nullable=False),
    sa.Column('hints', sa.Integer(), nullable=False),
    sa.Column('created_at', sa.Integer(), nullable=False),
    sa.Column('due_at', sa.Integer(), nullable=False),
    sa.CheckConstraint("state in ('new','tried','solved','revealed')", name=op.f('ck_training_item_state')),
    sa.ForeignKeyConstraint(['game_id'], ['game.id'], name=op.f('fk_training_item_game_id'), ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['player_id'], ['player.id'], name=op.f('fk_training_item_player_id'), ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['run_id'], ['analysis_run.id'], name=op.f('fk_training_item_run_id'), ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_training_item')),
    sa.UniqueConstraint('run_id', 'ply', name=op.f('uq_training_item_run_id_ply'))
    )
    with op.batch_alter_table('training_item', schema=None) as batch_op:
        batch_op.create_index(batch_op.f('ix_training_item_player_id_due_at'), ['player_id', 'due_at'], unique=False)

    op.create_table('training_attempt',
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('item_id', sa.String(), nullable=False),
    sa.Column('uci', sa.String(), nullable=False),
    sa.Column('san', sa.String(), nullable=False),
    sa.Column('verdict', sa.String(), nullable=False),
    sa.Column('verified_by', sa.String(), nullable=False),
    sa.Column('win_chance', sa.Double(), nullable=True),
    sa.Column('created_at', sa.Integer(), nullable=False),
    sa.CheckConstraint("verdict in ('correct','wrong','unverified')", name=op.f('ck_training_attempt_verdict')),
    sa.ForeignKeyConstraint(['item_id'], ['training_item.id'], name=op.f('fk_training_attempt_item_id'), ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_training_attempt'))
    )
    with op.batch_alter_table('training_attempt', schema=None) as batch_op:
        batch_op.create_index(batch_op.f('ix_training_attempt_item_id_created_at'), ['item_id', 'created_at'], unique=False)



def downgrade():
    with op.batch_alter_table('training_attempt', schema=None) as batch_op:
        batch_op.drop_index(batch_op.f('ix_training_attempt_item_id_created_at'))

    op.drop_table('training_attempt')
    with op.batch_alter_table('training_item', schema=None) as batch_op:
        batch_op.drop_index(batch_op.f('ix_training_item_player_id_due_at'))

    op.drop_table('training_item')
    with op.batch_alter_table('coach_message', schema=None) as batch_op:
        batch_op.drop_index(batch_op.f('ix_coach_message_thread_id_created_at'))

    op.drop_table('coach_message')
    with op.batch_alter_table('coach_thread', schema=None) as batch_op:
        batch_op.drop_index(batch_op.f('ix_coach_thread_player_id'))
        batch_op.drop_index(batch_op.f('ix_coach_thread_game_id'))

    op.drop_table('coach_thread')
