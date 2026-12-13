import argparse
import json
import urllib.error
import urllib.request


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--base-url", default="http://127.0.0.1:8000")
    args = parser.parse_args()

    def request(method, path, user=None, body=None):
        headers = {"Content-Type": "application/json"}
        if user:
            headers["Authorization"] = "Bearer " + user["access_token"]
        data = None if body is None else json.dumps(body).encode("utf-8")
        req = urllib.request.Request(args.base_url.rstrip("/") + path, data, headers, method=method)
        try:
            response = urllib.request.urlopen(req, timeout=10)
        except urllib.error.HTTPError as error:
            response = error
        with response:
            raw = response.read()
            return response.status, json.loads(raw) if raw else None

    def ok(method, path, user=None, body=None, expected=200):
        status, result = request(method, path, user, body)
        assert status == expected, f"{method} {path}: {status}, expected {expected}"
        return result

    host, member, outsider = [ok("POST", "/api/v1/profiles", expected=201) for _ in range(3)]
    room = ok(
        "POST",
        "/api/v1/sessions",
        host,
        {"title": "Проверка M2", "nickname": "Ведущий", "max_performers": 2},
        201,
    )
    person = ok(
        "POST",
        "/api/v1/sessions/join",
        member,
        {"join_code": room["join_code"], "nickname": "Участник"},
    )
    assert person["role"] == "MEMBER"
    prefix = "/api/v1/sessions/" + person["session_id"]
    assert ok("GET", prefix + "/queue", member) == []
    print("1. Созданы сессия и участник по коду. Роли HOST и MEMBER назначены сервером.")
    ok("GET", prefix + "/queue", outsider, expected=404)
    ok("POST", prefix + "/start", member, expected=403)
    print("2. Посторонний не читает очередь: 404. Участник не запускает сессию: 403.")
    song = ok("POST", prefix + "/requests", member, {"song": "  Песня  "}, 201)
    assert song["author_id"] == person["id"] and song["song"] == "Песня"
    path = prefix + "/requests/" + song["id"]
    ok("PUT", path + "/answer", member, {"choice": "SING"})
    ok("PATCH", path, host, {"song": "Чужая"}, 403)
    ok("PATCH", path, member, {"song": "Новая песня"})
    ok("POST", prefix + "/start", host)
    ok("POST", prefix + "/queue/next", host, expected=409)
    print("3. Чужая правка запрещена: 403. Смена песни сбросила SING: вызов отклонен с 409.")
    ok("PUT", path + "/answer", member, {"choice": "SING"})
    called = ok("POST", prefix + "/queue/next", host)
    assert called["performer_ids"] == [person["id"]]
    ok("POST", prefix + "/finish", host, expected=409)
    ok("POST", prefix + f"/queue/{song['id']}/start", host)
    ok("POST", prefix + f"/queue/{song['id']}/complete", host)
    ok("POST", prefix + "/finish", host)
    history = ok("GET", prefix + "/history", member)
    assert len(history) == 1 and history[0]["song"] == "Новая песня"
    ok("POST", prefix + "/requests", member, {"song": "Поздно"}, 409)
    print(
        "4. Выступление вызвано, начато и завершено. "
        "История сохранена, FINISHED доступна для чтения."
    )
    print("Демонстрация M2 пройдена. Тестовые профили и завершенная сессия остаются в БД.")


if __name__ == "__main__":
    main()
