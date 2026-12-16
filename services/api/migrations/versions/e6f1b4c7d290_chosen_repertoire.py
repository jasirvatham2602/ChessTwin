"""openings a player has chosen for their repertoire

Revision ID: e6f1b4c7d290
Revises: c5d9e2f8a361
Create Date: 2026-12-16 03:00:00

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = 'e6f1b4c7d290'
down_revision: Union[str, Sequence[str], None] = 'c5d9e2f8a361'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column('players', sa.Column('repertoire', sa.JSON(), nullable=True))


def downgrade() -> None:
    op.drop_column('players', 'repertoire')
