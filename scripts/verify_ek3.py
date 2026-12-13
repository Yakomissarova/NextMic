"""Офлайн-сверка сохранённых свидетельств EK3. Запуск из корня репозитория."""

import hashlib
import json
import re
import xml.etree.ElementTree as ET
from pathlib import Path
from zipfile import ZipFile

ROOT = Path("docs/ek3")
RC = "e4f5a1372e3e7edcc4b7aaf876477fce7a295d54"


def check(ok, label):
    if not ok:
        raise ValueError(f"Evidence mismatch: {label}")


def sha(data):
    return hashlib.sha256(data).hexdigest()


def read(name):
    return json.loads((ROOT / name).read_bytes())


def versions(items):
    return sorted((re.sub(r"[-_.]+", "-", x["name"]).lower(), x["version"]) for x in items)


def findings(report):
    return sorted(
        (
            v["PkgName"],
            v["InstalledVersion"],
            v["VulnerabilityID"],
            v["Severity"],
            v.get("FixedVersion", ""),
        )
        for r in report["Results"]
        for v in r.get("Vulnerabilities", [])
    )


def tests(data, expected):
    suite = ET.fromstring(data)[0]
    check(len(suite.findall("testcase")) == int(suite.attrib["tests"]) == expected, "tests")
    for field in ("failures", "errors", "skipped"):
        check(suite.attrib[field] == "0", field)


def verify():
    manifest = (ROOT / "SHA256SUMS").read_text().splitlines()
    for line in manifest:
        digest, name = line.split("  ", 1)
        check(sha((ROOT / name).read_bytes()) == digest, name)
    names = set()
    for item in read("ci/artifacts.json"):
        kind = item["name"].split("-")[0]
        names.add(kind)
        path = ROOT / "ci" / f"{kind}.zip"
        check(item["digest"] == "sha256:" + sha(path.read_bytes()), kind)
        with ZipFile(path) as archive:
            meta = json.loads(archive.read(f"run-info-{kind}.json"))
            check(meta["checked_commit"] == RC and not meta["tracked_tree_changes"], kind)
            for name, digest in meta["report_sha256"].items():
                check(sha(archive.read(Path(name).name)) == digest, name)
            if kind == "tests":
                tests(archive.read("unit.xml"), 44)
                tests(archive.read("integration.xml"), 129)
    check(names == {"container", "sast", "secrets", "dependencies", "tests", "image"}, "CI")
    tests((ROOT / "local/test-all.xml").read_bytes(), 175)
    tests((ROOT / "local/race.xml").read_bytes(), 2)
    with (
        ZipFile(ROOT / "ci/dependencies.zip") as audit,
        ZipFile(ROOT / "ci/image.zip") as ci,
        ZipFile(ROOT / "local/image.zip") as local,
    ):
        deps = json.loads(audit.read("pip-audit.json"))["dependencies"]
        components = json.loads(local.read("sbom.json"))["components"]
        pypi = [c for c in components if "pypi/" in c.get("purl", "")]
        check(len(deps) == 23 and versions(deps) == versions(pypi), "runtime")
        check(not any(d["vulns"] for d in deps), "pip-audit")
        rows = findings(json.loads(local.read("trivy.json")))
        check(
            len(rows) == 343 and rows == findings(json.loads(ci.read("image-scan.json"))), "Trivy"
        )
    summary = read("http/summary.json")
    data = (ROOT / "http/http.jsonl").read_bytes()
    check(summary["passed"] and sha(data) == summary["http_sha256"], "HTTP")
    events = [json.loads(line) for line in data.splitlines()]
    check(len(events) == summary["requests"] == 68, "HTTP count")
    for i, row in enumerate(events, 1):
        check(row["n"] == i and row["status"] == row["expected"], f"HTTP #{i}")
    check(len(summary["coverage"]) == 22, "OpenAPI")
    protected = 0
    for op in summary["coverage"]:
        rows = [r for r in events if r["method"] + " " + r["route"] == op["operation"]]
        check([r["n"] for r in rows] == op["requests"], op["operation"])
        good = [r for r in rows if 200 <= r["status"] < 300]
        check(good, op["operation"])
        if any(r["actor"] != "anonymous" for r in good):
            protected += 1
            check(any(r["status"] == 401 and not r["authorization"] for r in rows), op["operation"])
    check(protected == 19, "protected")
    print("OK: 6 archives, 173 CI / 175 local tests, 23 packages, 343 Trivy rows, 68 requests")


if __name__ == "__main__":
    verify()
