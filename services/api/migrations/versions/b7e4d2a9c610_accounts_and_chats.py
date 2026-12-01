"""accounts, sessions, player owners and saved chats

Revision ID: b7e4d2a9c610
Revises: a3c1f0b2d9e4
Create Date: 2026-12-01 12:00:00

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = 'b7e4d2a9c610'
down_revision: Union[str, Sequence[str], None] = 'a3c1f0b2d9e4'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

CHILDREN = ("games", "moves", "insights", "drill_attempts", "twin_models")


def _columns() -> list[sa.Column]:
    return [
        sa.Column('id', sa.Integer(), primary_key=True),
        sa.Column('platform', sa.String(length=16), nullable=False),
        sa.Column('username', sa.String(length=64), nullable=False),
        sa.Column('display_name', sa.String(length=64), nullable=False),
        sa.Column('import_status', sa.String(length=16), nullable=False),
        sa.Column('import_done', sa.Integer(), nullable=False),
        sa.Column('import_skipped', sa.Integer(), nullable=False),
        sa.Column('import_error', sa.String(length=500), nullable=True),
        sa.Column('last_synced_at', sa.DateTime(), nullable=True),
        sa.Column('analysis_status', sa.String(length=16), nullable=False),
        sa.Column('analysis_done', sa.Integer(), nullable=False),
        sa.Column('analysis_total', sa.Integer(), nullable=False),
        sa.Column('analysis_error', sa.String(length=500), nullable=True),
        sa.Column('latest_game_ms', sa.BigInteger(), nullable=True),
    ]


def upgrade() -> None:
    bind = op.get_bind()
    sqlite = bind.dialect.name == "sqlite"

    def state() -> dict:
        counts = {t: bind.exec_driver_sql(f"SELECT count(*) FROM {t}").scalar() for t in ("players", *CHILDREN)}
        return {**counts, "orphans": len(bind.exec_driver_sql("PRAGMA foreign_key_check").fetchall())}

    before = state() if sqlite else {}
    op.create_table('users',
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('username', sa.String(length=32), nullable=False),
    sa.Column('password_hash', sa.String(length=200), nullable=True),
    sa.Column('recovery_hash', sa.String(length=64), nullable=True),
    sa.Column('google_sub', sa.String(length=255), nullable=True),
    sa.Column('created_at', sa.DateTime(), nullable=False),
    sa.PrimaryKeyConstraint('id'),
    sa.UniqueConstraint('google_sub'),
    sa.UniqueConstraint('username'),
    sqlite_autoincrement=True
    )
    op.create_table('user_sessions',
    sa.Column('token_hash', sa.String(length=64), nullable=False),
    sa.Column('user_id', sa.Integer(), nullable=False),
    sa.Column('created_at', sa.DateTime(), nullable=False),
    sa.Column('expires_at', sa.DateTime(), nullable=False),
    sa.ForeignKeyConstraint(['user_id'], ['users.id'], ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('token_hash')
    )
    op.create_index('ix_user_sessions_user_id', 'user_sessions', ['user_id'])

    if sqlite:
        # SQLite can only change a table's unique constraint by rebuilding the table. With foreign keys on,
        # dropping the old copy would cascade and delete every game (migrations/env.py turns them off).
        if bind.exec_driver_sql("PRAGMA foreign_keys").scalar():
            raise RuntimeError("Foreign keys must be off while the players table is rebuilt.")
        old = sa.Table('players', sa.MetaData(), *_columns(), sqlite_autoincrement=True)
        batch = op.batch_alter_table('players', copy_from=old, recreate='always')
        index_where = {"sqlite_where": sa.text("user_id IS NULL")}
    else:
        op.drop_constraint('players_platform_username_key', 'players', type_='unique')
        batch = op.batch_alter_table('players')
        index_where = {"postgresql_where": sa.text("user_id IS NULL")}
    with batch as b:
        b.add_column(sa.Column('user_id', sa.Integer(), nullable=True))
        b.create_foreign_key('fk_players_user', 'users', ['user_id'], ['id'], ondelete='CASCADE')
        b.create_unique_constraint('uq_players_owner_handle', ['user_id', 'platform', 'username'])
    # The rebuild drops the table's indexes; on Postgres the old one is still there.
    if sqlite:
        op.create_index('ix_players_username', 'players', ['username'])
    op.create_index('ix_players_user_id', 'players', ['user_id'])
    op.create_index('uq_players_unowned_handle', 'players', ['platform', 'username'], unique=True, **index_where)
    if sqlite:
        after = state()
        if after != before:
            raise RuntimeError(f"Rebuilding the players table changed the data: {before} became {after}")

    op.create_table('conversations',
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('player_id', sa.Integer(), nullable=False),
    sa.Column('title', sa.String(length=80), nullable=False),
    sa.Column('created_at', sa.DateTime(), nullable=False),
    sa.Column('updated_at', sa.DateTime(), nullable=False),
    sa.ForeignKeyConstraint(['player_id'], ['players.id'], ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id')
    )
    op.create_index('ix_conversations_player_id', 'conversations', ['player_id'])
    op.create_table('conversation_messages',
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('conversation_id', sa.Integer(), nullable=False),
    sa.Column('role', sa.String(length=10), nullable=False),
    sa.Column('content', sa.Text(), nullable=False),
    sa.Column('reply', sa.JSON(), nullable=True),
    sa.Column('created_at', sa.DateTime(), nullable=False),
    sa.ForeignKeyConstraint(['conversation_id'], ['conversations.id'], ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id')
    )
    op.create_index('ix_conversation_messages_conversation_id', 'conversation_messages', ['conversation_id'])


def downgrade() -> None:
    # Accounts own private copies of the same player, which the old schema can't hold.
    raise NotImplementedError("Restore a backup from before this migration instead.")
