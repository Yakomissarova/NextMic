"""Локальная демонстрация до появления API M2. Запуск из корня: uv run -m scripts.demo_m3."""

from uuid import UUID, uuid4

import httpx2
from sqlalchemy import insert

from app.db.session import get_engine
from app.modules.sessions.models import KaraokeSession, Participant, SongAnswer, SongRequest


def main():
    room, host, guest, first, second = [uuid4() for _ in range(5)]
    with httpx2.Client(base_url="http://127.0.0.1:8000/api/v1/", trust_env=False) as api:
        profiles = []
        for _ in range(3):
            result = api.post("profiles")
            assert result.status_code == 201
            profiles.append(result.json())

        # Только начальные данные M2. Все операции M3 идут по HTTP под ролью API.
        with get_engine().begin() as db:
            db.execute(insert(KaraokeSession).values(id=room, state="RUNNING", max_performers=2))
            for index, (pid, role) in enumerate([(host, "HOST"), (guest, "MEMBER")]):
                db.execute(
                    insert(Participant).values(
                        id=pid, session_id=room, user_id=UUID(profiles[index]["id"]), role=role
                    )
                )
            for position, rid in enumerate([first, second], 1):
                db.execute(
                    insert(SongRequest).values(
                        id=rid,
                        session_id=room,
                        author_id=guest,
                        song=f"Демо {position}",
                        position=position,
                    )
                )
                for pid in (guest, host):
                    db.execute(
                        insert(SongAnswer).values(
                            request_id=rid, session_id=room, participant_id=pid, choice="SING"
                        )
                    )

        def call(path, code=200, actor=0, body=None):
            method = "GET" if path in ("queue", "history") else "POST"
            response = api.request(
                method,
                f"sessions/{room}/{path}",
                json=body,
                headers={"Authorization": "Bearer " + profiles[actor]["access_token"]},
            )
            print(method, path, response.status_code)
            assert response.status_code == code, response.text
            return response.json()

        call("queue", 404, actor=2)
        call("queue/next", 403, actor=1)
        assert call("queue/next")["request_id"] == str(first)
        call("queue/next", 409)
        call(f"queue/{first}/skip", body={"refused_ids": [str(guest)]})
        assert call("queue", actor=1)[-1]["request_id"] == str(first)
        assert call("queue/next")["request_id"] == str(second)
        call(f"queue/{second}/start")
        call(f"queue/{second}/complete")
        call(f"queue/{second}/complete", 409)
        events = call("history", actor=1)
        assert [e["event_type"] for e in events] == ["SKIPPED", "COMPLETED"]
        assert events[0]["refused_ids"] == [str(guest)]
        assert set(events[1]["performer_ids"]) == {str(host), str(guest)}
        print("Один пропуск, одно завершение дуэта. Учебная сессия сохранена.")


if __name__ == "__main__":
    main()
