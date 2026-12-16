"""debriefs, arena, tournament folders and students

Revision ID: c5d9e2f8a361
Revises: a8c3e1f7b240
Create Date: 2026-12-15 22:30:00

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = 'c5d9e2f8a361'
down_revision: Union[str, Sequence[str], None] = 'a8c3e1f7b240'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def _player(name: str = 'player_id') -> list:
    return [sa.Column(name, sa.Integer(), nullable=False), sa.ForeignKeyConstraint([name], ['players.id'], ondelete='CASCADE')]


def upgrade() -> None:
    op.add_column('players', sa.Column('watch', sa.Boolean(), server_default='0', nullable=False))
    op.create_table('game_debriefs',
        sa.Column('game_id', sa.Integer(), nullable=False),
        *_player(),
        sa.Column('created_at', sa.DateTime(), nullable=False),
        sa.Column('seen', sa.Boolean(), nullable=False),
        sa.Column('data', sa.JSON(), nullable=False),
        sa.ForeignKeyConstraint(['game_id'], ['games.id'], ondelete='CASCADE'),
        sa.PrimaryKeyConstraint('game_id'))
    op.create_table('arena_events',
        sa.Column('id', sa.Integer(), nullable=False),
        *_player(),
        sa.Column('name', sa.String(length=80), nullable=False),
        sa.Column('created_at', sa.DateTime(), nullable=False),
        sa.Column('status', sa.String(length=16), nullable=False),
        sa.Column('data', sa.JSON(), nullable=False),
        sa.PrimaryKeyConstraint('id'))
    op.create_table('tournament_folders',
        sa.Column('id', sa.Integer(), nullable=False),
        *_player(),
        sa.Column('created_at', sa.DateTime(), nullable=False),
        sa.Column('data', sa.JSON(), nullable=False),
        sa.PrimaryKeyConstraint('id'))
    op.create_table('students',
        sa.Column('id', sa.Integer(), nullable=False),
        *_player(),
        *_player('student_id'),
        sa.Column('created_at', sa.DateTime(), nullable=False),
        sa.Column('data', sa.JSON(), nullable=False),
        sa.PrimaryKeyConstraint('id'))
    for table in ('game_debriefs', 'arena_events', 'tournament_folders', 'students'):
        op.create_index(op.f(f'ix_{table}_player_id'), table, ['player_id'], unique=False)
    op.create_index(op.f('ix_students_student_id'), 'students', ['student_id'], unique=False)


def downgrade() -> None:
    for table in ('students', 'tournament_folders', 'arena_events', 'game_debriefs'):
        op.drop_table(table)
    op.drop_column('players', 'watch')
