"""Настройка отдельной роли в выделенной локальной PostgreSQL после миграций."""

import os

import psycopg
from psycopg import sql

from app.core.config import get_settings


def provision(connection: psycopg.Connection, password: str) -> None:
    role = connection.execute(
        "SELECT rolsuper, rolcreaterole, rolcreatedb, rolreplication, rolbypassrls, "
        "EXISTS (SELECT FROM pg_auth_members WHERE member = r.oid) "
        "FROM pg_roles r WHERE rolname = 'nextmic_api'"
    ).fetchone()
    if not password or (role and any(role)):
        raise RuntimeError("Unsafe API role configuration")
    if not role:
        connection.execute(
            sql.SQL("CREATE ROLE nextmic_api LOGIN NOINHERIT PASSWORD {}").format(
                sql.Literal(password)
            )
        )
    connection.execute("GRANT USAGE ON SCHEMA public TO nextmic_api")
    connection.execute("GRANT SELECT, INSERT ON users, participants TO nextmic_api")
    connection.execute("GRANT SELECT, INSERT, DELETE ON saved_songs, assignments TO nextmic_api")
    connection.execute(
        "GRANT SELECT, INSERT, UPDATE ON karaoke_sessions, song_requests TO nextmic_api"
    )
    connection.execute("GRANT SELECT, INSERT, UPDATE, DELETE ON song_answers TO nextmic_api")
    connection.execute("REVOKE ALL ON history_events, history_performers FROM nextmic_api")
    connection.execute("GRANT SELECT, INSERT ON history_events, history_performers TO nextmic_api")
    unsafe = connection.execute(
        "SELECT 1 FROM pg_class WHERE oid IN ('history_events'::regclass, "
        "'history_performers'::regclass) AND (pg_has_role('nextmic_api', relowner, 'MEMBER') "
        "OR has_table_privilege('nextmic_api',oid,'UPDATE,DELETE,TRUNCATE'))"
    ).fetchone()
    if unsafe:
        raise RuntimeError("Unsafe history ownership or grants")


if __name__ == "__main__":
    settings = get_settings()
    with psycopg.connect(
        host=settings.db_host,
        port=settings.db_port,
        dbname=settings.db_name,
        user=settings.db_user,
        password=settings.db_password.get_secret_value(),
    ) as db:
        provision(db, os.environ["NEXTMIC_API_PASSWORD"])
