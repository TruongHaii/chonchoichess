"""core tables"""
from alembic import op
import sqlalchemy as sa

revision = '0001'
down_revision = None


def upgrade():
    op.create_table('game',
    sa.Column('id', sa.String(), nullable=False),
    sa.Column('source', sa.String(), nullable=False),
    sa.Column('source_game_key', sa.String(), nullable=False),
    sa.Column('url', sa.String(), nullable=True),
    sa.Column('pgn', sa.String(), nullable=False),
    sa.Column('pgn_hash', sa.String(), nullable=False),
    sa.Column('raw_hash', sa.String(), nullable=True),
    sa.Column('initial_fen', sa.String(), nullable=False),
    sa.Column('white_name', sa.String(), nullable=False),
    sa.Column('black_name', sa.String(), nullable=False),
    sa.Column('white_rating', sa.Integer(), nullable=True),
    sa.Column('black_rating', sa.Integer(), nullable=True),
    sa.Column('white_result', sa.String(), nullable=True),
    sa.Column('black_result', sa.String(), nullable=True),
    sa.Column('final_result', sa.String(), nullable=False),
    sa.Column('termination', sa.String(), nullable=False),
    sa.Column('end_time_utc', sa.Integer(), nullable=True),
    sa.Column('time_class', sa.String(), nullable=True),
    sa.Column('time_control', sa.String(), nullable=True),
    sa.Column('rated', sa.Boolean(), nullable=True),
    sa.Column('rules', sa.String(), nullable=False),
    sa.Column('ply_count', sa.Integer(), nullable=False),
    sa.Column('headers_json', sa.JSON(), nullable=False),
    sa.Column('ingested_at', sa.Integer(), nullable=False),
    sa.CheckConstraint("source in ('chesscom','pgn')", name=op.f('ck_game_source')),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_game')),
    sa.UniqueConstraint('source_game_key', name=op.f('uq_game_source_game_key'))
    )
    with op.batch_alter_table('game', schema=None) as batch_op:
        batch_op.create_index(batch_op.f('ix_game_end_time_utc_id'), ['end_time_utc', 'id'], unique=False)

    op.create_table('player',
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('provider', sa.String(), nullable=False),
    sa.Column('normalized_username', sa.String(), nullable=False),
    sa.Column('display_name', sa.String(), nullable=False),
    sa.Column('profile_json', sa.JSON(), nullable=False),
    sa.Column('fetched_at', sa.Integer(), nullable=False),
    sa.Column('index_json', sa.JSON(), nullable=False),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_player')),
    sa.UniqueConstraint('normalized_username', name=op.f('uq_player_normalized_username'))
    )
    op.create_table('analysis_run',
    sa.Column('id', sa.String(), nullable=False),
    sa.Column('game_id', sa.String(), nullable=False),
    sa.Column('status', sa.String(), nullable=False),
    sa.Column('preset', sa.String(), nullable=False),
    sa.Column('engine_json', sa.JSON(), nullable=False),
    sa.Column('profile_json', sa.JSON(), nullable=False),
    sa.Column('versions_json', sa.JSON(), nullable=False),
    sa.Column('input_hash', sa.String(), nullable=False),
    sa.Column('cache_key', sa.String(), nullable=False),
    sa.Column('progress', sa.Integer(), nullable=False),
    sa.Column('total', sa.Integer(), nullable=False),
    sa.Column('created_at', sa.Integer(), nullable=False),
    sa.Column('started_at', sa.Integer(), nullable=True),
    sa.Column('finished_at', sa.Integer(), nullable=True),
    sa.Column('error_code', sa.String(), nullable=True),
    sa.Column('summary_json', sa.JSON(), nullable=True),
    sa.CheckConstraint("status in ('queued','running','completed','cancelled','failed')", name=op.f('ck_analysis_run_status')),
    sa.ForeignKeyConstraint(['game_id'], ['game.id'], name=op.f('fk_analysis_run_game_id'), ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_analysis_run'))
    )
    with op.batch_alter_table('analysis_run', schema=None) as batch_op:
        batch_op.create_index(batch_op.f('ix_analysis_run_game_id_cache_key_status'), ['game_id', 'cache_key', 'status'], unique=False)
        batch_op.create_index('uq_analysis_run_active', ['cache_key'], unique=True, sqlite_where=sa.text("status in ('queued','running')"))

    op.create_table('archive',
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('player_id', sa.Integer(), nullable=False),
    sa.Column('year_month', sa.String(), nullable=False),
    sa.Column('status', sa.String(), nullable=False),
    sa.Column('etag', sa.String(), nullable=True),
    sa.Column('last_modified', sa.String(), nullable=True),
    sa.Column('fresh_until', sa.Integer(), nullable=False),
    sa.Column('last_success_at', sa.Integer(), nullable=True),
    sa.Column('stored', sa.Integer(), nullable=False),
    sa.Column('skipped_json', sa.JSON(), nullable=False),
    sa.CheckConstraint("status in ('known','synced','error')", name=op.f('ck_archive_status')),
    sa.ForeignKeyConstraint(['player_id'], ['player.id'], name=op.f('fk_archive_player_id'), ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_archive')),
    sa.UniqueConstraint('player_id', 'year_month', name=op.f('uq_archive_player_id_year_month'))
    )
    op.create_table('move',
    sa.Column('game_id', sa.String(), nullable=False),
    sa.Column('ply', sa.Integer(), nullable=False),
    sa.Column('fullmove_no', sa.Integer(), nullable=False),
    sa.Column('side', sa.String(), nullable=False),
    sa.Column('san', sa.String(), nullable=False),
    sa.Column('uci', sa.String(), nullable=False),
    sa.Column('before_fen', sa.String(), nullable=False),
    sa.Column('after_fen', sa.String(), nullable=False),
    sa.Column('clock_ms', sa.Integer(), nullable=True),
    sa.ForeignKeyConstraint(['game_id'], ['game.id'], name=op.f('fk_move_game_id'), ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('game_id', 'ply', name=op.f('pk_move'))
    )
    op.create_table('player_game',
    sa.Column('player_id', sa.Integer(), nullable=False),
    sa.Column('game_id', sa.String(), nullable=False),
    sa.Column('player_color', sa.String(), nullable=False),
    sa.Column('derived_outcome', sa.String(), nullable=False),
    sa.ForeignKeyConstraint(['game_id'], ['game.id'], name=op.f('fk_player_game_game_id'), ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['player_id'], ['player.id'], name=op.f('fk_player_game_player_id'), ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('player_id', 'game_id', name=op.f('pk_player_game'))
    )
    with op.batch_alter_table('player_game', schema=None) as batch_op:
        batch_op.create_index(batch_op.f('ix_player_game_game_id'), ['game_id'], unique=False)

    op.create_table('move_analysis',
    sa.Column('run_id', sa.String(), nullable=False),
    sa.Column('ply', sa.Integer(), nullable=False),
    sa.Column('position_before', sa.JSON(), nullable=False),
    sa.Column('position_after', sa.JSON(), nullable=False),
    sa.Column('best_json', sa.JSON(), nullable=True),
    sa.Column('played_json', sa.JSON(), nullable=False),
    sa.Column('candidates', sa.JSON(), nullable=False),
    sa.Column('loss_cp', sa.Integer(), nullable=True),
    sa.Column('loss_win_pct', sa.Double(), nullable=True),
    sa.Column('accuracy', sa.Double(), nullable=True),
    sa.Column('category', sa.String(), nullable=True),
    sa.Column('reason_codes', sa.JSON(), nullable=False),
    sa.Column('flags', sa.JSON(), nullable=False),
    sa.Column('phase', sa.String(), nullable=False),
    sa.Column('book', sa.Boolean(), nullable=False),
    sa.Column('confidence', sa.String(), nullable=False),
    sa.Column('evidence_json', sa.JSON(), nullable=False),
    sa.ForeignKeyConstraint(['run_id'], ['analysis_run.id'], name=op.f('fk_move_analysis_run_id'), ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('run_id', 'ply', name=op.f('pk_move_analysis'))
    )
    op.create_table('saved_move',
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('profile', sa.String(), nullable=False),
    sa.Column('game_id', sa.String(), nullable=False),
    sa.Column('ply', sa.Integer(), nullable=False),
    sa.Column('run_id', sa.String(), nullable=True),
    sa.Column('kind', sa.String(), nullable=False),
    sa.Column('category', sa.String(), nullable=True),
    sa.Column('note', sa.String(), nullable=False),
    sa.Column('created_at', sa.Integer(), nullable=False),
    sa.CheckConstraint("kind in ('auto','manual')", name=op.f('ck_saved_move_kind')),
    sa.ForeignKeyConstraint(['game_id'], ['game.id'], name=op.f('fk_saved_move_game_id'), ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['run_id'], ['analysis_run.id'], name=op.f('fk_saved_move_run_id'), ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_saved_move')),
    sa.UniqueConstraint('profile', 'game_id', 'ply', 'run_id', name=op.f('uq_saved_move_profile_game_id_ply_run_id'))
    )
    with op.batch_alter_table('saved_move', schema=None) as batch_op:
        batch_op.create_index('uq_saved_move_manual', ['profile', 'game_id', 'ply'], unique=True, sqlite_where=sa.text('run_id IS NULL'))



def downgrade():
    with op.batch_alter_table('saved_move', schema=None) as batch_op:
        batch_op.drop_index('uq_saved_move_manual', sqlite_where=sa.text('run_id IS NULL'))

    op.drop_table('saved_move')
    op.drop_table('move_analysis')
    with op.batch_alter_table('player_game', schema=None) as batch_op:
        batch_op.drop_index(batch_op.f('ix_player_game_game_id'))

    op.drop_table('player_game')
    op.drop_table('move')
    op.drop_table('archive')
    with op.batch_alter_table('analysis_run', schema=None) as batch_op:
        batch_op.drop_index('uq_analysis_run_active', sqlite_where=sa.text("status in ('queued','running')"))
        batch_op.drop_index(batch_op.f('ix_analysis_run_game_id_cache_key_status'))

    op.drop_table('analysis_run')
    op.drop_table('player')
    with op.batch_alter_table('game', schema=None) as batch_op:
        batch_op.drop_index(batch_op.f('ix_game_end_time_utc_id'))

    op.drop_table('game')
