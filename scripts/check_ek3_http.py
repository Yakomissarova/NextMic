"""Проверка HTTP-контракта NextMic только на отдельном локальном Compose-стенде."""

import hashlib
import json
import re
from collections import Counter
from datetime import UTC, datetime
from http.client import HTTPConnection
from pathlib import Path
from uuid import UUID

OUT = Path("reports/ek3/http")
HOST = "127.0.0.1"
PORT = 8000
LIB = "/api/v1/library"
ROOMS = "/api/v1/sessions"
PROFILES = "/api/v1/profiles"
PUBLIC = {("GET", "/health"), ("GET", "/ready"), ("POST", PROFILES)}
UUID_PATTERN = re.compile(r"[a-f0-9]{8}(?:-[a-f0-9]{4}){3}-[a-f0-9]{12}")


def check(condition, message):
    if not condition:
        raise RuntimeError(message)


def send(method, path, token, body):
    headers = {"Accept": "application/json"}
    if token:
        headers["Authorization"] = "Bearer " + token
    data = None
    if body is not None:
        headers["Content-Type"] = "application/json"
        data = json.dumps(body, ensure_ascii=False).encode()
    client = HTTPConnection(HOST, PORT, timeout=10)
    try:
        client.request(method, path, data, headers)
        response = client.getresponse()
        raw = response.read()
        return response.status, dict(response.getheaders()), json.loads(raw) if raw else None
    finally:
        client.close()


def clean(obj):
    if isinstance(obj, dict):
        return {
            k: "[redacted]" if k in {"access_token", "join_code", "token_hash"} else clean(v)
            for k, v in obj.items()
        }
    if isinstance(obj, list):
        return [clean(v) for v in obj]
    return obj


class Contract:
    def __init__(self):
        status, _, schema = send("GET", "/openapi.json", None, None)
        check(status == 200 and schema["info"]["title"] == "NextMic", "Expected local NextMic")
        self.paths = {
            (m.upper(), p)
            for p, methods in schema["paths"].items()
            for m in methods
            if m in {"get", "post", "delete", "put", "patch"}
        }
        self.routes = {(m, re.sub(r"{[^}]+}", "{}", p)): p for m, p in self.paths}
        self.success = set()
        self.unauthorized = set()
        self.tokens = {}
        self.events = []
        self.started = datetime.now(UTC).isoformat()

    def call(self, actor, method, path, expected=200, body=None):
        route = self.routes[method, UUID_PATTERN.sub("{}", path)]
        key = method, route
        if actor and key not in self.unauthorized:
            # Такой же допустимый запрос без авторизации непосредственно перед действием.
            self.call(None, method, path, 401, body)
        status, headers, value = send(method, path, self.tokens.get(actor), body)
        headers = {k.lower(): v for k, v in headers.items()}
        number = len(self.events) + 1
        self.events.append(
            dict(
                n=number,
                time=datetime.now(UTC).isoformat(),
                actor=actor or "anonymous",
                method=method,
                route=route,
                path=path,
                authorization="Bearer [redacted]" if actor else None,
                request=clean(body),
                expected=expected,
                status=status,
                headers={
                    k: headers[k]
                    for k in ("content-type", "cache-control", "www-authenticate")
                    if k in headers
                },
                response=clean(value),
            )
        )
        check(status == expected, f"HTTP #{number}: expected {expected}, got {status}")
        if expected == 401:
            check(headers.get("www-authenticate") == "Bearer", "Missing Bearer challenge")
            self.unauthorized.add(key)
        if 200 <= status < 300:
            self.success.add(key)
            if actor or path == PROFILES:
                check(headers.get("cache-control") == "no-store", f"HTTP #{number}: cache policy")
        if value is not None:
            check(headers.get("content-type", "").startswith("application/json"), "Expected JSON")
        if path != PROFILES:
            check('"access_token"' not in json.dumps(value), "Token in business response")
        check('"token_hash"' not in json.dumps(value), "Internal field in response")
        return value

    def save(self, passed):
        OUT.mkdir(parents=True, exist_ok=True)
        data = "".join(json.dumps(row, ensure_ascii=False) + "\n" for row in self.events)
        check(all(t not in data for t in self.tokens.values()), "Token in evidence")
        (OUT / "http.jsonl").write_bytes(data.encode())
        summary = {
            "passed": passed,
            "started": self.started,
            "ended": datetime.now(UTC).isoformat(),
            "target": f"http://{HOST}:{PORT}",
            "requests": len(self.events),
            "counts": dict(Counter(row["status"] for row in self.events)),
            "http_sha256": hashlib.sha256(data.encode()).hexdigest(),
            "declared": len(self.paths),
            "protected": len(self.paths - PUBLIC),
            "success": len(self.success),
            "anonymous_401": len(self.unauthorized),
            "coverage": [
                {
                    "operation": m + " " + p,
                    "requests": [
                        r["n"] for r in self.events if (r["method"], r["route"]) == (m, p)
                    ],
                }
                for m, p in sorted(self.paths)
            ],
        }
        (OUT / "summary.json").write_text(json.dumps(summary, indent=2) + "\n", encoding="utf-8")
        print(
            "HTTP",
            len(self.events),
            "success",
            len(self.success),
            "protected with 401",
            len(self.unauthorized),
            "passed",
            passed,
        )


def run(audit):
    call = audit.call
    call(None, "GET", "/health")
    call(None, "GET", "/ready")
    for actor in ("host", "member", "visitor"):
        audit.tokens[actor] = call(None, "POST", PROFILES, 201)["access_token"]

    saved = call("member", "POST", LIB, 201, {"song": "Дуэт"})
    item = LIB + "/" + saved["id"]
    check(call("visitor", "GET", LIB) == [], "Lists mixed")
    call("visitor", "DELETE", item, 404)
    check(call("member", "GET", LIB) == [saved], "Library changed")
    call("member", "DELETE", item, 204)

    create = {"title": "Караоке", "nickname": "Ведущий", "max_performers": 2}
    room = call("host", "POST", ROOMS, 201, create)
    call("visitor", "POST", ROOMS, 201, create)
    invite = {"join_code": room["join_code"], "nickname": "Гость"}
    joined = call("member", "POST", ROOMS + "/join", 200, invite)
    check(joined["role"] == "MEMBER" and joined["session_id"] == room["id"], "Join contract")
    base = ROOMS + "/" + str(UUID(joined["session_id"]))
    queue = base + "/queue"
    history = base + "/history"
    requests = base + "/requests"
    check(call("member", "GET", base)["state"] == "CREATED", "Unexpected state")
    members = call("member", "GET", base + "/participants")
    check(sorted(p["role"] for p in members) == ["HOST", "MEMBER"], "Roles")
    singers = {p["id"] for p in members}
    call("visitor", "GET", queue, 404)
    call("member", "POST", base + "/start", 403)
    call("host", "POST", base + "/start")
    first = call("member", "POST", requests, 201, {"song": saved["song"]})
    check(first["author_id"] == joined["id"], "Wrong author")
    req = requests + "/" + first["id"]
    call("member", "PUT", req + "/answer", 200, {"choice": "SING"})
    call("host", "PATCH", req, 403, {"song": "Проверка"})
    call("member", "PATCH", req, 200, {"song": "Новый дуэт"})
    call("host", "POST", queue + "/next", 409)
    second = call("host", "POST", requests, 201, {"song": "Вторая"})
    for song in (first, second):
        for actor in ("host", "member"):
            call(actor, "PUT", requests + "/" + song["id"] + "/answer", 200, {"choice": "SING"})

    call("member", "POST", queue + "/next", 403)
    called = call("host", "POST", queue + "/next")
    check(called["request_id"] == first["id"] and set(called["performer_ids"]) == singers, "Duet")
    call("host", "POST", queue + "/next", 409)
    call("host", "POST", base + "/finish", 409)
    skip = queue + "/" + first["id"] + "/skip"
    refused = {"refused_ids": [joined["id"]]}
    call("member", "POST", skip, 403, refused)
    call("host", "POST", skip, 200, refused)
    check(call("member", "GET", queue)[-1]["request_id"] == first["id"], "Skip order")
    old = call("member", "GET", history)
    check(
        len(old) == 1
        and old[0]["event_type"] == "SKIPPED"
        and old[0]["refused_ids"] == refused["refused_ids"],
        "Refusals",
    )
    call("member", "DELETE", req)
    check(call("host", "POST", queue + "/next")["request_id"] == second["id"], "Next")
    show = queue + "/" + second["id"]
    for action in ("/start", "/complete"):
        call("member", "POST", show + action, 403)
        call("host", "POST", show + action)
    call("host", "POST", show + "/complete", 409)
    call("member", "POST", base + "/finish", 403)
    call("host", "POST", base + "/finish")
    call("member", "POST", requests, 409, {"song": "После завершения"})
    call("visitor", "GET", history, 404)
    check(call("member", "GET", queue) == [], "Queue after finish")
    events = call("member", "GET", history)
    check(
        len(events) == 2
        and events[:1] == old
        and events[1]["event_type"] == "COMPLETED"
        and set(events[1]["performer_ids"]) == singers,
        "History or duplicate credit",
    )
    check(audit.success == audit.paths, "Incomplete positive coverage")
    check(audit.unauthorized == audit.paths - PUBLIC, "Incomplete anonymous coverage")


if __name__ == "__main__":
    audit = Contract()
    passed = False
    try:
        run(audit)
        passed = True
    finally:
        audit.save(passed)
