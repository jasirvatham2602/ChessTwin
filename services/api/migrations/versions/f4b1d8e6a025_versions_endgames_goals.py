"""twin versions, endgame attempts and coach goals

Revision ID: f4b1d8e6a025
Revises: e2a7c5d9f114
Create Date: 2026-12-15 20:10:00

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = 'f4b1d8e6a025'
down_revision: Union[str, Sequence[str], None] = 'e2a7c5d9f114'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def _table(name: str, *columns: sa.Column) -> None:
    op.create_table(name,
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('player_id', sa.Integer(), nullable=False),
    *columns,
    sa.ForeignKeyConstraint(['player_id'], ['players.id'], ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id')
    )
    op.create_index(op.f(f'ix_{name}_player_id'), name, ['player_id'], unique=False)


def upgrade() -> None:
    _table('twin_versions',
        sa.Column('kind', sa.String(length=8), nullable=False),
        sa.Column('name', sa.String(length=60), nullable=False),
        sa.Column('trained_at', sa.DateTime(), nullable=False),
        sa.Column('starts', sa.DateTime(), nullable=False),
        sa.Column('ends', sa.DateTime(), nullable=False),
        sa.Column('games', sa.Integer(), nullable=False),
        sa.Column('positions', sa.Integer(), nullable=False),
        sa.Column('rating', sa.Integer(), nullable=False),
        sa.Column('base_model', sa.String(length=64), nullable=False),
        sa.Column('weights', sa.LargeBinary(), nullable=False),
        sa.Column('metrics', sa.JSON(), nullable=False))
    _table('endgame_attempts',
        sa.Column('key', sa.String(length=40), nullable=False),
        sa.Column('solved', sa.Boolean(), nullable=False),
        sa.Column('created_at', sa.DateTime(), nullable=False))
    _table('coach_goals',
        sa.Column('text', sa.String(length=200), nullable=False),
        sa.Column('created_at', sa.DateTime(), nullable=False))


def downgrade() -> None:
    for name in ('coach_goals', 'endgame_attempts', 'twin_versions'):
        op.drop_index(op.f(f'ix_{name}_player_id'), table_name=name)
        op.drop_table(name)
