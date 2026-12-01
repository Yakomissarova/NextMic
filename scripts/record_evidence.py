"""Записывает происхождение и хеши отчётов, не выводя настройки и секреты."""

import argparse
import hashlib
import json
import os
import platform
import subprocess
from datetime import UTC, datetime
from importlib import metadata
from pathlib import Path


def git_output(*args: str) -> str:
    return subprocess.check_output(["git", *args], text=True).strip()


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("kind")
    parser.add_argument("--image-id")
    args = parser.parse_args()
    reports = Path("reports")
    reports.mkdir(exist_ok=True)
    versions = {}
    for package in ["fastapi", "sqlalchemy", "alembic", "pytest", "bandit", "pip-audit"]:
        try:
            versions[package] = metadata.version(package)
        except metadata.PackageNotFoundError:
            pass
    result = {
        "kind": args.kind,
        "recorded_at": datetime.now(UTC).isoformat(),
        "checked_commit": git_output("rev-parse", "HEAD"),
        "tracked_tree_changes": git_output("status", "--porcelain", "--untracked-files=no"),
        "pull_request_head": os.environ.get("NEXTMIC_PR_HEAD"),
        "ci_run_url": (
            f"https://github.com/{os.environ['GITHUB_REPOSITORY']}/actions/runs/"
            f"{os.environ['GITHUB_RUN_ID']}"
            if "GITHUB_RUN_ID" in os.environ
            else None
        ),
        "python": platform.python_version(),
        "packages": versions,
        "image_id": args.image_id,
        "report_sha256": {
            str(path): hashlib.sha256(path.read_bytes()).hexdigest()
            for path in sorted(reports.rglob("*"))
            if path.is_file() and not path.name.startswith("run-info-")
        },
    }
    (reports / f"run-info-{args.kind}.json").write_text(
        json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )


if __name__ == "__main__":
    main()
