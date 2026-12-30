"""Deterministic offline evaluation — no network, fixed seed, exact checks.

Run from the repo root: ``python eval/run_eval.py``
"""

from __future__ import annotations

import sys
from datetime import date, datetime
from decimal import Decimal
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from hostelmanager import analytics  # noqa: E402
from hostelmanager.billing import (  # noqa: E402
    arrears_aging,
    balance,
    deposit_refund,
    generate_monthly_dues,
    late_fee,
    payment_reminder,
    record_payment,
)
from hostelmanager.complaints import Priority, classify_priority, infer_category, Category  # noqa: E402
from hostelmanager.dataio import import_rooms_csv  # noqa: E402
from hostelmanager.models import Allocation, Hostel, Preferences, Room, Student, WaitlistEntry, compatibility_score  # noqa: E402
from hostelmanager.operations import split_mess_cost  # noqa: E402
from hostelmanager.sample import build_demo_state  # noqa: E402

CHECKS: list[tuple[str, bool]] = []


def check(name: str, condition: bool) -> None:
    CHECKS.append((name, bool(condition)))
    print(f"{'PASS' if condition else 'FAIL'}  {name}")


def main() -> int:
    # Allocation + capacity + waitlist promotion
    hostel = Hostel("Eval Hostel")
    hostel.add_room(Room("101", 0, 2, Decimal("10000"), attached_bath=True))
    for i in range(1, 4):
        hostel.add_student(Student(f"S{i}", f"Student {i}", "0300-0000000"))
    first = hostel.allocate("S1", on=date(2026, 12, 1))
    hostel.allocate("S2", on=date(2026, 12, 1))
    third = hostel.allocate("S3", on=date(2026, 12, 1))
    check("first allocation gets a bed", isinstance(first, Allocation))
    check("full hostel waitlists instead of overfilling", isinstance(third, WaitlistEntry))
    check("occupancy never exceeds capacity", hostel.occupied_beds(date(2026, 12, 2)) == 2)
    promoted = hostel.checkout("S1", on=date(2026, 12, 5))
    check("checkout promotes waitlist", len(promoted) == 1 and promoted[0].student_id == "S3")

    # Compatibility
    early = Preferences(sleep_time="22:00", study_hours=6, cleanliness=5)
    late = Preferences(sleep_time="02:00", study_hours=1, smoking=True, cleanliness=1)
    check("identical preferences score 100", compatibility_score(early, early) == 100)
    check("opposite preferences score low", compatibility_score(early, late) < 40)

    # Billing math
    dues = generate_monthly_dues(hostel, "2026-12", Decimal("9000"), Decimal("4000"))
    # S1 checked out mid-month, so all three December residents get a due.
    check("one due per resident in month", len(dues) == 3)
    check("utilities split adds up exactly",
          sum(d.utilities for d in dues) == Decimal("4000"))
    due = dues[0]
    payments: list = []
    check("late fee is zero before due date",
          late_fee(due, payments, date(2026, 12, 10)) == 0)
    check("late fee 5 days = Rs 500",
          late_fee(due, payments, date(2026, 12, 15)) == Decimal("500"))
    check("late fee capped at Rs 3000",
          late_fee(due, payments, date(2027, 3, 1)) == Decimal("3000"))
    record_payment(payments, due, Decimal("5000"), date(2026, 12, 8))
    check("partial payment reduces balance",
          balance(due, payments, date(2026, 12, 10)) == due.subtotal - Decimal("5000"))
    reminder = payment_reminder(hostel.students[due.student_id], due, payments,
                                date(2026, 12, 15), "Eval Hostel")
    check("reminder is Roman Urdu with amount",
          "Assalamualaikum" in reminder and "baqaya" in reminder and "Rs" in reminder)
    aging = arrears_aging(dues, payments, date(2026, 12, 15))
    check("arrears aging buckets unpaid dues", aging["1-30"] > 0)

    # Deposit refund
    resident = hostel.students["S2"]
    resident.security_deposit = Decimal("15000")
    refund = deposit_refund(resident, {"paint": Decimal("2000")}, unpaid_dues=Decimal("1000"))
    check("deposit refund math", refund.refund_amount == Decimal("12000"))

    # Complaints NLP-ish rules
    check("Roman Urdu water complaint is urgent",
          classify_priority("Room mein pani nahi aa raha") == Priority.URGENT)
    check("wifi category inferred", infer_category("wifi slow hai") == Category.WIFI)

    # Mess split
    members = [Student(f"M{i}", f"Member {i}", "0300-0000000") for i in range(3)]
    shares = split_mess_cost(Decimal("10000"), members)
    check("mess split sums to total", sum(shares.values()) == Decimal("10000"))

    # CSV validation collects errors
    rooms, errors = import_rooms_csv(
        "number,floor,capacity,rent_per_bed,attached_bath,ac\n"
        "101,0,3,10000,yes,no\n102,x,3,10000,yes,no\n"
    )
    check("csv import keeps good rows, reports bad", len(rooms) == 1 and len(errors) == 1)

    # Seeded demo state is coherent
    state = build_demo_state()
    summary = analytics.dashboard_summary(state.hostel, state.dues, state.payments,
                                          state.complaints, as_of=state.as_of,
                                          now=datetime(2026, 12, 15, 23, 59))
    check("demo occupancy within capacity",
          0 < summary["occupied_beds"] <= summary["total_beds"])
    check("demo collection rate sane", 0 <= summary["collection_rate"] <= 1)
    check("demo dues match residents", len(state.dues) == summary["occupied_beds"])

    passed = sum(1 for _name, ok in CHECKS if ok)
    print(f"\n{passed}/{len(CHECKS)} eval checks passed")
    return 0 if passed == len(CHECKS) else 1


if __name__ == "__main__":
    raise SystemExit(main())
