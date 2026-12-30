"""Offline CLI over the seeded demo data.

Examples:
    hostelmanager occupancy
    hostelmanager dues --unpaid
    hostelmanager reminder STU-001
    hostelmanager complaints
    hostelmanager allocate-demo
"""

from __future__ import annotations

import argparse
import sys
from datetime import datetime

from . import analytics
from .billing import arrears_aging, balance, payment_reminder
from .complaints import overdue_complaints
from .models import Allocation
from .sample import build_demo_state


def _cmd_occupancy(state, _args) -> int:
    hostel = state.hostel
    print(f"{hostel.name}")
    print(f"Beds: {hostel.occupied_beds(state.as_of)}/{hostel.total_beds} occupied "
          f"({analytics.occupancy_rate(hostel, state.as_of):.0%}), "
          f"waitlist: {len(hostel.waitlist)}")
    for floor, info in analytics.occupancy_by_floor(hostel, state.as_of).items():
        print(f"  Floor {floor}: {info['occupied']}/{info['beds']} ({info['rate']:.0%})")
    return 0


def _cmd_dues(state, args) -> int:
    shown = 0
    for due in state.dues:
        outstanding = balance(due, state.payments, state.as_of)
        if args.unpaid and outstanding == 0:
            continue
        student = state.hostel.students[due.student_id]
        print(f"{due.due_id}  {student.name:<24} total Rs {due.subtotal:>7,}  "
              f"balance Rs {outstanding:>7,}")
        shown += 1
    aging = arrears_aging(state.dues, state.payments, state.as_of)
    print("Arrears aging: " + ", ".join(f"{k}=Rs {v:,}" for k, v in aging.items()))
    print(f"({shown} dues shown)")
    return 0


def _cmd_reminder(state, args) -> int:
    student = state.hostel.students.get(args.student_id)
    if student is None:
        print(f"Unknown student {args.student_id}", file=sys.stderr)
        return 1
    due = next((d for d in state.dues if d.student_id == args.student_id), None)
    if due is None:
        print(f"No dues found for {args.student_id}", file=sys.stderr)
        return 1
    print(payment_reminder(student, due, state.payments, state.as_of, state.hostel.name))
    return 0


def _cmd_complaints(state, _args) -> int:
    now = datetime.combine(state.as_of, datetime.max.time())
    for complaint in state.complaints:
        flag = " OVERDUE" if complaint.is_overdue(now) else ""
        print(f"{complaint.complaint_id} [{complaint.priority.value:<6}] "
              f"{complaint.category.value:<11} {complaint.status.value:<11} "
              f"Room {complaint.room_number}: {complaint.title}{flag}")
    print(f"Overdue: {len(overdue_complaints(state.complaints, now))} of "
          f"{len(state.complaints)} complaints")
    return 0


def _cmd_allocate_demo(state, _args) -> int:
    """Show compatibility-based suggestions for the first waitlisted student."""
    if not state.hostel.waitlist:
        print("Waitlist khali hai — sab ko bed mil gaya.")
        return 0
    entry = state.hostel.waitlist[0]
    student = state.hostel.students[entry.student_id]
    print(f"Waitlist par pehla student: {student.name} ({student.student_id})")
    suggestions = state.hostel.suggest_rooms(student.student_id, state.as_of)
    if suggestions:
        for room, score in suggestions:
            print(f"  Room {room.number}: compatibility {score}/100, "
                  f"rent Rs {room.rent_per_bed:,}/bed")
    else:
        print("  Filhal koi bed khali nahi — checkout par waitlist promote hogi.")
    # Demonstrate promotion: check out one resident, waitlist fills the bed.
    resident = state.hostel.active_allocations(state.as_of)[0]
    promoted = state.hostel.checkout(resident.student_id, state.as_of)
    for allocation in promoted:
        if isinstance(allocation, Allocation):
            name = state.hostel.students[allocation.student_id].name
            print(f"Checkout ke baad {name} ko Room {allocation.room_number} "
                  f"bed {allocation.bed_label} mil gaya.")
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="hostelmanager",
                                     description="Offline hostel management CLI (sample data).")
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("occupancy", help="bed occupancy by floor")
    dues = sub.add_parser("dues", help="monthly dues and arrears")
    dues.add_argument("--unpaid", action="store_true", help="only show unpaid dues")
    reminder = sub.add_parser("reminder", help="Roman Urdu payment reminder preview")
    reminder.add_argument("student_id")
    sub.add_parser("complaints", help="complaints with SLA status")
    sub.add_parser("allocate-demo", help="waitlist + roommate compatibility demo")
    return parser


_COMMANDS = {
    "occupancy": _cmd_occupancy,
    "dues": _cmd_dues,
    "reminder": _cmd_reminder,
    "complaints": _cmd_complaints,
    "allocate-demo": _cmd_allocate_demo,
}


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    state = build_demo_state()
    return _COMMANDS[args.command](state, args)


if __name__ == "__main__":
    raise SystemExit(main())
