"""Профили и изолированные личные списки M1."""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0002"
down_revision: str | None = "0001"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "users",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("token_hash", sa.String(64), nullable=False),
        sa.CheckConstraint("char_length(token_hash) = 64", name=op.f("ck_users_token_hash_length")),
        sa.PrimaryKeyConstraint("id", name="pk_users"),
        sa.UniqueConstraint("token_hash", name="uq_users_token_hash"),
    )
    op.create_table(
        "saved_songs",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("owner_id", sa.Uuid(), nullable=False),
        sa.Column("song", sa.String(200), nullable=False),
        sa.CheckConstraint(
            "char_length(song) BETWEEN 1 AND 200", name=op.f("ck_saved_songs_song_length")
        ),
        sa.ForeignKeyConstraint(
            ["owner_id"], ["users.id"], name="fk_saved_songs_owner_id_users", ondelete="RESTRICT"
        ),
        sa.PrimaryKeyConstraint("id", name="pk_saved_songs"),
    )
    op.create_index("ix_saved_songs_owner_id", "saved_songs", ["owner_id"])


def downgrade() -> None:
    op.drop_index("ix_saved_songs_owner_id", table_name="saved_songs")
    op.drop_table("saved_songs")
    op.drop_table("users")
