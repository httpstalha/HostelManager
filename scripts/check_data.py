"""Validate the sample CSV files in data/ parse cleanly.

Run from the repo root: ``python scripts/check_data.py``
"""

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from hostelmanager.dataio import (  # noqa: E402
    import_payments_csv,
    import_rooms_csv,
    import_students_csv,
)

CHECKS = [
    ("sample_rooms.csv", import_rooms_csv),
    ("sample_students.csv", import_students_csv),
    ("sample_payments.csv", import_payments_csv),
]


def main() -> int:
    failed = False
    for filename, importer in CHECKS:
        path = ROOT / "data" / filename
        records, errors = importer(path.read_text(encoding="utf-8"))
        status = "OK " if not errors and records else "FAIL"
        if errors or not records:
            failed = True
        print(f"{status} {filename}: {len(records)} records, {len(errors)} errors")
        for error in errors:
            print(f"     {error}")
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
