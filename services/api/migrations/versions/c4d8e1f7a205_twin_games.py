"""games played against a twin

Revision ID: c4d8e1f7a205
Revises: b7e4d2a9c610
Create Date: 2026-12-01 20:00:00

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = 'c4d8e1f7a205'
down_revision: Union[str, Sequence[str], None] = 'b7e4d2a9c610'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table('twin_games',
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('player_id', sa.Integer(), nullable=False),
    sa.Column('client_id', sa.String(length=64), nullable=False),
    sa.Column('created_at', sa.DateTime(), nullable=False),
    sa.Column('color', sa.String(length=5), nullable=False),
    sa.Column('opp_handle', sa.String(length=80), nullable=True),
    sa.Column('opp_name', sa.String(length=80), nullable=False),
    sa.Column('opp_kind', sa.String(length=8), nullable=False),
    sa.Column('opp_rating', sa.Integer(), nullable=True),
    sa.Column('mode', sa.String(length=8), nullable=False),
    sa.Column('time_control', sa.String(length=8), nullable=True),
    sa.Column('speed', sa.String(length=16), nullable=True),
    sa.Column('start_fen', sa.String(length=100), nullable=True),
    sa.Column('result', sa.String(length=4), nullable=False),
    sa.Column('termination', sa.String(length=16), nullable=False),
    sa.Column('source', sa.String(length=16), nullable=False),
    sa.Column('source_game_id', sa.Integer(), nullable=True),
    sa.Column('plies', sa.Integer(), nullable=False),
    sa.Column('moves', sa.JSON(), nullable=False),
    sa.Column('analysis_status', sa.String(length=16), nullable=False),
    sa.Column('analysis_done', sa.Integer(), nullable=False),
    sa.Column('analysis_total', sa.Integer(), nullable=False),
    sa.Column('analysis_error', sa.String(length=500), nullable=True),
    sa.Column('evals', sa.JSON(), nullable=True),
    sa.Column('report', sa.JSON(), nullable=True),
    sa.ForeignKeyConstraint(['player_id'], ['players.id'], ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['source_game_id'], ['games.id'], ondelete='SET NULL'),
    sa.PrimaryKeyConstraint('id'),
    sa.UniqueConstraint('player_id', 'client_id', name='uq_twin_games_client'),
    sqlite_autoincrement=True
    )
    op.create_index('ix_twin_games_source_game_id', 'twin_games', ['source_game_id'])


def downgrade() -> None:
    op.drop_table('twin_games')
