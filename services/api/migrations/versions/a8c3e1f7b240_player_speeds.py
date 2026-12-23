"""the speeds a player's games are imported at

Revision ID: a8c3e1f7b240
Revises: f4b1d8e6a025
Create Date: 2026-12-15 21:00:00

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = 'a8c3e1f7b240'
down_revision: Union[str, Sequence[str], None] = 'f4b1d8e6a025'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column('players', sa.Column('speeds', sa.JSON(), nullable=True))


def downgrade() -> None:
    op.drop_column('players', 'speeds')
