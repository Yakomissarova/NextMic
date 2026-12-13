"""Короткая демонстрация M1 на своём локальном стенде. Токены не печатаются."""

import argparse
import json
import urllib.error
import urllib.request


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--base-url", default="http://127.0.0.1:8000")
    args = parser.parse_args()

    def request(method, path, token=None, body=None):
        headers = {"Content-Type": "application/json"}
        if token:
            headers["Authorization"] = "Bearer " + token
        data = None if body is None else json.dumps(body).encode("utf-8")
        req = urllib.request.Request(args.base_url.rstrip("/") + path, data, headers, method=method)
        try:
            response = urllib.request.urlopen(req, timeout=10)
        except urllib.error.HTTPError as error:
            response = error
        with response:
            raw = response.read()
            return response.status, json.loads(raw) if raw else None

    status_a, a = request("POST", "/api/v1/profiles")
    status_b, b = request("POST", "/api/v1/profiles")
    assert status_a == status_b == 201, "Profile creation failed"
    print("1. Созданы профили A и B: 201. Токены получены и не печатаются.")

    status, _ = request("GET", "/api/v1/library")
    assert status == 401, "Missing token must be rejected"
    print("2. Просмотр без токена: 401.")

    status_a, song_a = request(
        "POST", "/api/v1/library", a["access_token"], {"song": "  Учебная песня A  "}
    )
    status_b, song_b = request(
        "POST", "/api/v1/library", b["access_token"], {"song": "Учебная песня B"}
    )
    assert status_a == status_b == 201
    assert song_a["song"] == "Учебная песня A"
    assert request("GET", "/api/v1/library", a["access_token"])[1] == [song_a]
    assert request("GET", "/api/v1/library", b["access_token"])[1] == [song_b]
    print("3. A видит только песню A, B — только песню B. Пробелы по краям удалены.")

    status, _ = request("DELETE", "/api/v1/library/" + song_a["id"], b["access_token"])
    assert status == 404
    assert request("GET", "/api/v1/library", a["access_token"])[1] == [song_a]
    print("4. B пытается удалить песню A: 404. Запись A сохранена.")

    status, _ = request(
        "POST",
        "/api/v1/library",
        b["access_token"],
        {"song": "Подмена владельца", "owner_id": a["id"]},
    )
    assert status == 422
    assert request("GET", "/api/v1/library", a["access_token"])[1] == [song_a]
    print("5. Подмена владельца в JSON: 422. Чужой список не изменён.")

    assert request("DELETE", "/api/v1/library/" + song_a["id"], a["access_token"])[0] == 204
    assert request("GET", "/api/v1/library", a["access_token"])[1] == []
    assert request("GET", "/api/v1/library", b["access_token"])[1] == [song_b]
    assert request("DELETE", "/api/v1/library/" + song_b["id"], b["access_token"])[0] == 204
    print("6. Владелец удаляет свою песню: 204. Другой список не затронут.")
    print("Демонстрация M1 пройдена. Песни удалены; два учебных профиля остаются в БД.")


if __name__ == "__main__":
    main()
