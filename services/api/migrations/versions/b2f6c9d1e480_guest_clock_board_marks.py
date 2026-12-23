"""guest clock and drawings kept on the account

Revision ID: b2f6c9d1e480
Revises: a9d4c7e2b153
Create Date: 2026-12-22 21:20:00

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = 'b2f6c9d1e480'
down_revision: Union[str, Sequence[str], None] = 'a9d4c7e2b153'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column('guest_games', sa.Column('left_ms', sa.Integer(), nullable=True))
    op.add_column('guest_games', sa.Column('increment_ms', sa.Integer(), nullable=True))
    op.create_table('board_marks',
    sa.Column('player_id', sa.Integer(), nullable=False),
    sa.Column('key', sa.String(length=80), nullable=False),
    sa.Column('data', sa.Text(), nullable=False),
    sa.Column('updated_at', sa.DateTime(), nullable=False),
    sa.ForeignKeyConstraint(['player_id'], ['players.id'], ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('player_id', 'key')
    )


def downgrade() -> None:
    op.drop_table('board_marks')
    op.drop_column('guest_games', 'increment_ms')
    op.drop_column('guest_games', 'left_ms')
