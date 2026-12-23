"""predict yourself answers

Revision ID: e2a7c5d9f114
Revises: d1f6a9c3b802
Create Date: 2026-12-15 15:40:00

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = 'e2a7c5d9f114'
down_revision: Union[str, Sequence[str], None] = 'd1f6a9c3b802'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table('self_predictions',
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('player_id', sa.Integer(), nullable=False),
    sa.Column('game_id', sa.Integer(), nullable=False),
    sa.Column('ply', sa.Integer(), nullable=False),
    sa.Column('today_uci', sa.String(length=5), nullable=False),
    sa.Column('original_guess', sa.String(length=5), nullable=False),
    sa.Column('twin_guess', sa.String(length=5), nullable=True),
    sa.Column('recalled', sa.Boolean(), nullable=False),
    sa.Column('twin_right', sa.Boolean(), nullable=True),
    sa.Column('today_loss', sa.Float(), nullable=True),
    sa.Column('original_loss', sa.Float(), nullable=True),
    sa.Column('created_at', sa.DateTime(), nullable=False),
    sa.ForeignKeyConstraint(['game_id'], ['games.id'], ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['player_id'], ['players.id'], ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id')
    )
    op.create_index(op.f('ix_self_predictions_player_id'), 'self_predictions', ['player_id'], unique=False)


def downgrade() -> None:
    op.drop_index(op.f('ix_self_predictions_player_id'), table_name='self_predictions')
    op.drop_table('self_predictions')
