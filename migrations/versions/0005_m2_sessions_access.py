"""M2: session details and participant nicknames."""

import secrets

import sqlalchemy as sa
from alembic import op

revision = "0005"
down_revision = "0004"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("karaoke_sessions", sa.Column("title", sa.String(120), nullable=True))
    op.add_column("karaoke_sessions", sa.Column("join_code", sa.String(16), nullable=True))
    op.add_column("participants", sa.Column("nickname", sa.String(80), nullable=True))
    connection = op.get_bind()
    rooms = connection.execute(sa.text("SELECT id FROM karaoke_sessions")).scalars().all()
    used = set()
    for room_id in rooms:
        code = secrets.token_hex(8)
        while code in used:
            code = secrets.token_hex(8)
        used.add(code)
        connection.execute(
            sa.text("UPDATE karaoke_sessions SET title = :title, join_code = :code WHERE id = :id"),
            {"id": room_id, "title": "Встреча", "code": code},
        )
    connection.execute(sa.text("UPDATE participants SET nickname = 'Участник'"))
    op.alter_column("karaoke_sessions", "title", nullable=False)
    op.alter_column("karaoke_sessions", "join_code", nullable=False)
    op.alter_column("participants", "nickname", nullable=False)
    op.create_check_constraint(
        "ck_karaoke_sessions_title_length",
        "karaoke_sessions",
        "char_length(title) BETWEEN 1 AND 120",
    )
    op.create_check_constraint(
        "ck_karaoke_sessions_join_code_format", "karaoke_sessions", "join_code ~ '^[0-9a-f]{16}$'"
    )
    op.create_unique_constraint("uq_session_join_code", "karaoke_sessions", ["join_code"])
    op.create_check_constraint(
        "ck_participants_nickname_length", "participants", "char_length(nickname) BETWEEN 1 AND 80"
    )


def downgrade() -> None:
    op.drop_constraint("ck_participants_nickname_length", "participants", type_="check")
    op.drop_constraint("uq_session_join_code", "karaoke_sessions", type_="unique")
    op.drop_constraint("ck_karaoke_sessions_join_code_format", "karaoke_sessions", type_="check")
    op.drop_constraint("ck_karaoke_sessions_title_length", "karaoke_sessions", type_="check")
    op.drop_column("participants", "nickname")
    op.drop_column("karaoke_sessions", "join_code")
    op.drop_column("karaoke_sessions", "title")
