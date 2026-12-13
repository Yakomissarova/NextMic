"""queue_history

Revision ID: 0004
Revises: 0003
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0004"
down_revision: str | Sequence[str] | None = "0003"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "assignments",
        sa.Column("session_id", sa.Uuid(), nullable=False),
        sa.Column("request_id", sa.Uuid(), nullable=False),
        sa.Column("participant_id", sa.Uuid(), nullable=False),
        sa.ForeignKeyConstraint(
            ["session_id", "participant_id"],
            ["participants.session_id", "participants.id"],
            name=op.f("fk_assignments_session_id_participants"),
            onupdate="RESTRICT",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["session_id", "request_id"],
            ["song_requests.session_id", "song_requests.id"],
            name=op.f("fk_assignments_session_id_song_requests"),
            onupdate="RESTRICT",
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("request_id", "participant_id", name=op.f("pk_assignments")),
    )
    op.create_index("ix_assignments_session", "assignments", ["session_id"], unique=False)
    op.create_table(
        "history_events",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("session_id", sa.Uuid(), nullable=False),
        sa.Column("request_id", sa.Uuid(), nullable=False),
        sa.Column("song", sa.String(length=200), nullable=False),
        sa.Column("event_type", sa.String(length=10), nullable=False),
        sa.Column("sequence", sa.BigInteger(), sa.Identity(always=True), nullable=False),
        sa.Column(
            "occurred_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("clock_timestamp()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "event_type IN ('COMPLETED','SKIPPED')", name=op.f("ck_history_events_event_type")
        ),
        sa.ForeignKeyConstraint(
            ["session_id", "request_id"],
            ["song_requests.session_id", "song_requests.id"],
            name=op.f("fk_history_events_session_id_song_requests"),
            onupdate="RESTRICT",
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_history_events")),
        sa.UniqueConstraint("session_id", "id", name="uq_event_identity"),
    )
    op.create_index("ix_event_order", "history_events", ["session_id", "sequence"], unique=True)
    op.create_index(
        "one_completion_per_request",
        "history_events",
        ["request_id"],
        unique=True,
        postgresql_where=sa.text("event_type = 'COMPLETED'"),
    )
    op.create_table(
        "history_performers",
        sa.Column("session_id", sa.Uuid(), nullable=False),
        sa.Column("history_event_id", sa.Uuid(), nullable=False),
        sa.Column("participant_id", sa.Uuid(), nullable=False),
        sa.Column("refused", sa.Boolean(), nullable=False),
        sa.ForeignKeyConstraint(
            ["session_id", "history_event_id"],
            ["history_events.session_id", "history_events.id"],
            name=op.f("fk_history_performers_session_id_history_events"),
            onupdate="RESTRICT",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["session_id", "participant_id"],
            ["participants.session_id", "participants.id"],
            name=op.f("fk_history_performers_session_id_participants"),
            onupdate="RESTRICT",
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint(
            "history_event_id", "participant_id", name=op.f("pk_history_performers")
        ),
    )
    op.create_index("ix_performers_session", "history_performers", ["session_id"], unique=False)


def downgrade() -> None:
    op.drop_index("ix_performers_session", table_name="history_performers")
    op.drop_table("history_performers")
    op.drop_index(
        "one_completion_per_request",
        table_name="history_events",
        postgresql_where=sa.text("event_type = 'COMPLETED'"),
    )
    op.drop_index("ix_event_order", table_name="history_events")
    op.drop_table("history_events")
    op.drop_index("ix_assignments_session", table_name="assignments")
    op.drop_table("assignments")
