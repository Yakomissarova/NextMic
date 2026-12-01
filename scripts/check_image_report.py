"""Условие CI по полному Trivy JSON; не заменяет разбор остальных находок."""

import json
import sys
from pathlib import Path


def main() -> int:
    try:
        report = json.loads(Path(sys.argv[1]).read_text(encoding="utf-8"))
        if report.get("SchemaVersion") != 2 or not report.get("Results"):
            raise ValueError("Expected a non-empty Trivy schema v2 image report")
        vulnerabilities = [
            finding
            for result in report["Results"]
            for finding in result.get("Vulnerabilities") or []
        ]
        blocking = [
            finding
            for finding in vulnerabilities
            if finding.get("Severity") in {"HIGH", "CRITICAL"} and finding.get("FixedVersion")
        ]
    except (OSError, ValueError, TypeError, KeyError, IndexError, AttributeError) as error:
        print(f"Image gate cannot evaluate report: {error}", file=sys.stderr)
        return 2

    print(f"Image findings: {len(vulnerabilities)}; fixable HIGH/CRITICAL: {len(blocking)}")
    for finding in blocking:
        print(
            f"{finding['VulnerabilityID']} {finding['PkgName']} "
            f"{finding['InstalledVersion']} -> {finding['FixedVersion']}"
        )
    return 1 if blocking else 0


if __name__ == "__main__":
    raise SystemExit(main())
