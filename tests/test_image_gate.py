import json
import subprocess
import sys

import pytest


@pytest.mark.parametrize(
    ("severity", "fixed_version", "expected_exit"),
    [("HIGH", "2.0", 1), ("CRITICAL", "2.0", 1), ("HIGH", "", 0), ("MEDIUM", "2.0", 0)],
)
def test_image_gate_policy(tmp_path, severity, fixed_version, expected_exit):
    report = tmp_path / "image.json"
    report.write_text(
        json.dumps(
            {
                "SchemaVersion": 2,
                "Results": [
                    {
                        "Vulnerabilities": [
                            {
                                "VulnerabilityID": "TEST-EXAMPLE",
                                "PkgName": "example",
                                "InstalledVersion": "1.0",
                                "Severity": severity,
                                "FixedVersion": fixed_version,
                            }
                        ]
                    }
                ],
            }
        )
    )

    result = subprocess.run([sys.executable, "scripts/check_image_report.py", str(report)])

    assert result.returncode == expected_exit


def test_image_gate_rejects_missing_scan_results(tmp_path):
    report = tmp_path / "image.json"
    report.write_text('{"SchemaVersion": 2}')

    result = subprocess.run([sys.executable, "scripts/check_image_report.py", str(report)])

    assert result.returncode == 2
