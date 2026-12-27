"""days of use and daily totals

Revision ID: c7e1a4d9b350
Revises: b2f6c9d1e480
Create Date: 2026-12-27 01:00:00

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = 'c7e1a4d9b350'
down_revision: Union[str, Sequence[str], None] = 'b2f6c9d1e480'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table('activity_days',
    sa.Column('user_id', sa.Integer(), nullable=False),
    sa.Column('day', sa.Date(), nullable=False),
    sa.ForeignKeyConstraint(['user_id'], ['users.id'], ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('user_id', 'day')
    )
    op.create_index(op.f('ix_activity_days_day'), 'activity_days', ['day'], unique=False)
    op.create_table('daily_counts',
    sa.Column('day', sa.Date(), nullable=False),
    sa.Column('name', sa.String(length=40), nullable=False),
    sa.Column('count', sa.Integer(), nullable=False),
    sa.PrimaryKeyConstraint('day', 'name')
    )


def downgrade() -> None:
    op.drop_table('daily_counts')
    op.drop_index(op.f('ix_activity_days_day'), table_name='activity_days')
    op.drop_table('activity_days')
