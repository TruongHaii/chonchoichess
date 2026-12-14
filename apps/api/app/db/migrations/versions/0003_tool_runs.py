"""Runs of the analysis tools of milestone 3. A new table only, nothing existing changes."""
from alembic import op
import sqlalchemy as sa

revision = '0003'
down_revision = '0002'


def upgrade():
    op.create_table('tool_run',
    sa.Column('id', sa.String(), nullable=False),
    sa.Column('tool_id', sa.String(), nullable=False),
    sa.Column('tool_version', sa.String(), nullable=False),
    sa.Column('game_id', sa.String(), nullable=True),
    sa.Column('player_id', sa.Integer(), nullable=True),
    sa.Column('review_id', sa.String(), nullable=True),
    sa.Column('ply', sa.Integer(), nullable=True),
    sa.Column('settings_json', sa.JSON(), nullable=False),
    sa.Column('cache_key', sa.String(), nullable=False),
    sa.Column('status', sa.String(), nullable=False),
    sa.Column('result_json', sa.JSON(), nullable=True),
    sa.Column('error_code', sa.String(), nullable=True),
    sa.Column('created_at', sa.Integer(), nullable=False),
    sa.Column('finished_at', sa.Integer(), nullable=True),
    sa.Column('seconds', sa.Double(), nullable=True),
    sa.CheckConstraint("status in ('queued','running','completed','partial','unavailable','failed','cancelled')", name=op.f('ck_tool_run_status')),
    sa.ForeignKeyConstraint(['game_id'], ['game.id'], name=op.f('fk_tool_run_game_id'), ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['player_id'], ['player.id'], name=op.f('fk_tool_run_player_id'), ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['review_id'], ['analysis_run.id'], name=op.f('fk_tool_run_review_id'), ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_tool_run'))
    )
    with op.batch_alter_table('tool_run', schema=None) as batch_op:
        batch_op.create_index(batch_op.f('ix_tool_run_cache_key_status'), ['cache_key', 'status'], unique=False)
        batch_op.create_index(batch_op.f('ix_tool_run_game_id_tool_id'), ['game_id', 'tool_id'], unique=False)


def downgrade():
    op.drop_table('tool_run')
