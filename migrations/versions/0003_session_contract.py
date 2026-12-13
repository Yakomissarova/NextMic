"""session_contract

Revision ID: 0003
Revises: 0002
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0003"
down_revision: str | Sequence[str] | None = "0002"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "karaoke_sessions",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("state", sa.String(length=10), nullable=False),
        sa.Column("max_performers", sa.Integer(), nullable=False),
        sa.CheckConstraint(
            "state IN ('CREATED','RUNNING','FINISHED')", name=op.f("ck_karaoke_sessions_state")
        ),
        sa.CheckConstraint("max_performers >= 1", name=op.f("ck_karaoke_sessions_positive_limit")),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_karaoke_sessions")),
    )
    op.create_table(
        "participants",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("session_id", sa.Uuid(), nullable=False),
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("role", sa.String(length=10), nullable=False),
        sa.CheckConstraint("role IN ('HOST','MEMBER')", name=op.f("ck_participants_role")),
        sa.ForeignKeyConstraint(
            ["session_id"],
            ["karaoke_sessions.id"],
            name=op.f("fk_participants_session_id_karaoke_sessions"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["user_id"],
            ["users.id"],
            name=op.f("fk_participants_user_id_users"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_participants")),
        sa.UniqueConstraint("session_id", "id", name="uq_participant_identity"),
        sa.UniqueConstraint("session_id", "user_id", name="uq_session_user"),
    )
    op.create_index(
        "one_host_per_session",
        "participants",
        ["session_id"],
        unique=True,
        postgresql_where=sa.text("role = 'HOST'"),
    )
    op.create_table(
        "song_requests",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("session_id", sa.Uuid(), nullable=False),
        sa.Column("author_id", sa.Uuid(), nullable=False),
        sa.Column("song", sa.String(length=200), nullable=False),
        sa.Column("position", sa.BigInteger(), nullable=False),
        sa.Column("state", sa.String(length=10), nullable=False),
        sa.Column("withdrawn", sa.Boolean(), nullable=False),
        sa.CheckConstraint(
            "NOT withdrawn OR state = 'QUEUED'", name=op.f("ck_song_requests_withdrawn")
        ),
        sa.CheckConstraint(
            "state IN ('QUEUED','CALLED','SINGING','COMPLETED')",
            name=op.f("ck_song_requests_state"),
        ),
        sa.CheckConstraint(
            "char_length(song) BETWEEN 1 AND 200", name=op.f("ck_song_requests_song_length")
        ),
        sa.ForeignKeyConstraint(
            ["session_id", "author_id"],
            ["participants.session_id", "participants.id"],
            name=op.f("fk_song_requests_session_id_participants"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_song_requests")),
        sa.UniqueConstraint("session_id", "id", name="uq_request_identity"),
        sa.UniqueConstraint("session_id", "position", name="uq_queue_position"),
    )
    op.create_index(
        "one_active_request_per_session",
        "song_requests",
        ["session_id"],
        unique=True,
        postgresql_where=sa.text("state IN ('CALLED','SINGING')"),
    )
    op.create_table(
        "song_answers",
        sa.Column("session_id", sa.Uuid(), nullable=False),
        sa.Column("request_id", sa.Uuid(), nullable=False),
        sa.Column("participant_id", sa.Uuid(), nullable=False),
        sa.Column("choice", sa.String(length=6), nullable=False),
        sa.CheckConstraint("choice IN ('SING','LISTEN','NO')", name=op.f("ck_song_answers_choice")),
        sa.ForeignKeyConstraint(
            ["session_id", "participant_id"],
            ["participants.session_id", "participants.id"],
            name=op.f("fk_song_answers_session_id_participants"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["session_id", "request_id"],
            ["song_requests.session_id", "song_requests.id"],
            name=op.f("fk_song_answers_session_id_song_requests"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("request_id", "participant_id", name=op.f("pk_song_answers")),
    )
    op.create_index("ix_answers_session", "song_answers", ["session_id"], unique=False)


def downgrade() -> None:
    op.drop_index("ix_answers_session", table_name="song_answers")
    op.drop_table("song_answers")
    op.drop_index(
        "one_active_request_per_session",
        table_name="song_requests",
        postgresql_where=sa.text("state IN ('CALLED','SINGING')"),
    )
    op.drop_table("song_requests")
    op.drop_index(
        "one_host_per_session", table_name="participants", postgresql_where=sa.text("role = 'HOST'")
    )
    op.drop_table("participants")
    op.drop_table("karaoke_sessions")
