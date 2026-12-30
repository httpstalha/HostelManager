"""CSV import/export for rooms, students and payments.

Imports never raise on a bad row: valid records are returned together with
a list of ``"row N: reason"`` errors so a warden can fix the sheet.
"""

from __future__ import annotations

import csv
import io
from datetime import date
from decimal import Decimal, InvalidOperation

from .billing import Payment
from .models import Preferences, Room, Student

TRUE_VALUES = {"true", "yes", "y", "1", "haan"}
FALSE_VALUES = {"false", "no", "n", "0", "nahi", ""}


def _parse_bool(value: str, field_name: str) -> bool:
    lowered = value.strip().lower()
    if lowered in TRUE_VALUES:
        return True
    if lowered in FALSE_VALUES:
        return False
    raise ValueError(f"{field_name} must be yes/no, got {value!r}")


def _parse_date(value: str) -> date | None:
    value = value.strip()
    return date.fromisoformat(value) if value else None


def _rows(content: str) -> list[dict[str, str]]:
    reader = csv.DictReader(io.StringIO(content.strip()))
    if reader.fieldnames is None:
        return []
    return [
        {(key or "").strip(): (value or "").strip() for key, value in row.items()}
        for row in reader
    ]


def import_rooms_csv(content: str) -> tuple[list[Room], list[str]]:
    """Parse rooms CSV: number,floor,capacity,rent_per_bed,attached_bath,ac."""
    rooms, errors, seen = [], [], set()
    for index, row in enumerate(_rows(content), start=2):  # row 1 is the header
        try:
            number = row.get("number", "")
            if number in seen:
                raise ValueError(f"duplicate room {number}")
            room = Room(
                number=number,
                floor=int(row.get("floor", "")),
                capacity=int(row.get("capacity", "")),
                rent_per_bed=Decimal(row.get("rent_per_bed", "")),
                attached_bath=_parse_bool(row.get("attached_bath", ""), "attached_bath"),
                ac=_parse_bool(row.get("ac", ""), "ac"),
            )
            seen.add(number)
            rooms.append(room)
        except (ValueError, InvalidOperation) as exc:
            errors.append(f"row {index}: {exc}")
    return rooms, errors


def import_students_csv(content: str) -> tuple[list[Student], list[str]]:
    """Parse students CSV with optional preference columns."""
    students, errors, seen = [], [], set()
    for index, row in enumerate(_rows(content), start=2):
        try:
            student_id = row.get("student_id", "")
            if student_id in seen:
                raise ValueError(f"duplicate student {student_id}")
            student = Student(
                student_id=student_id,
                name=row.get("name", ""),
                phone=row.get("phone", ""),
                university=row.get("university", ""),
                check_in=_parse_date(row.get("check_in", "")),
                check_out=_parse_date(row.get("check_out", "")),
                guardian_name=row.get("guardian_name", ""),
                guardian_phone=row.get("guardian_phone", ""),
                cnic=row.get("cnic", ""),
                preferences=Preferences(
                    sleep_time=row.get("sleep_time") or "23:00",
                    study_hours=float(row.get("study_hours") or 4),
                    smoking=_parse_bool(row.get("smoking", ""), "smoking"),
                    cleanliness=int(row.get("cleanliness") or 3),
                ),
                mess_opt_in=_parse_bool(row.get("mess_opt_in", "yes"), "mess_opt_in"),
                security_deposit=Decimal(row.get("security_deposit") or "0"),
            )
            seen.add(student_id)
            students.append(student)
        except (ValueError, InvalidOperation) as exc:
            errors.append(f"row {index}: {exc}")
    return students, errors


def import_payments_csv(content: str) -> tuple[list[Payment], list[str]]:
    """Parse payments CSV: payment_id,student_id,due_id,amount,paid_on,method."""
    payments, errors, seen = [], [], set()
    for index, row in enumerate(_rows(content), start=2):
        try:
            payment_id = row.get("payment_id", "")
            if payment_id in seen:
                raise ValueError(f"duplicate payment {payment_id}")
            paid_on = _parse_date(row.get("paid_on", ""))
            if paid_on is None:
                raise ValueError("paid_on is required")
            payment = Payment(
                payment_id=payment_id,
                student_id=row.get("student_id", ""),
                due_id=row.get("due_id", ""),
                amount=Decimal(row.get("amount", "")),
                paid_on=paid_on,
                method=row.get("method") or "cash",
            )
            seen.add(payment_id)
            payments.append(payment)
        except (ValueError, InvalidOperation) as exc:
            errors.append(f"row {index}: {exc}")
    return payments, errors


def _to_csv(fieldnames: list[str], rows: list[dict]) -> str:
    buffer = io.StringIO()
    writer = csv.DictWriter(buffer, fieldnames=fieldnames)
    writer.writeheader()
    writer.writerows(rows)
    return buffer.getvalue()


def export_rooms_csv(rooms: list[Room]) -> str:
    return _to_csv(
        ["number", "floor", "capacity", "rent_per_bed", "attached_bath", "ac"],
        [{
            "number": r.number, "floor": r.floor, "capacity": r.capacity,
            "rent_per_bed": r.rent_per_bed,
            "attached_bath": "yes" if r.attached_bath else "no",
            "ac": "yes" if r.ac else "no",
        } for r in rooms],
    )


def export_students_csv(students: list[Student]) -> str:
    return _to_csv(
        ["student_id", "name", "phone", "university", "check_in", "check_out",
         "guardian_name", "guardian_phone", "cnic", "sleep_time", "study_hours",
         "smoking", "cleanliness", "mess_opt_in", "security_deposit"],
        [{
            "student_id": s.student_id, "name": s.name, "phone": s.phone,
            "university": s.university,
            "check_in": s.check_in.isoformat() if s.check_in else "",
            "check_out": s.check_out.isoformat() if s.check_out else "",
            "guardian_name": s.guardian_name, "guardian_phone": s.guardian_phone,
            "cnic": s.cnic, "sleep_time": s.preferences.sleep_time,
            "study_hours": s.preferences.study_hours,
            "smoking": "yes" if s.preferences.smoking else "no",
            "cleanliness": s.preferences.cleanliness,
            "mess_opt_in": "yes" if s.mess_opt_in else "no",
            "security_deposit": s.security_deposit,
        } for s in students],
    )


def export_payments_csv(payments: list[Payment]) -> str:
    return _to_csv(
        ["payment_id", "student_id", "due_id", "amount", "paid_on", "method"],
        [{
            "payment_id": p.payment_id, "student_id": p.student_id,
            "due_id": p.due_id, "amount": p.amount,
            "paid_on": p.paid_on.isoformat(), "method": p.method,
        } for p in payments],
    )
