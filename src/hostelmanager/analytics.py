"""Occupancy, revenue and complaint analytics for the warden/owner."""

from __future__ import annotations

from collections import Counter
from datetime import date, datetime
from decimal import Decimal

from .billing import Due, Payment, amount_paid, balance
from .complaints import Complaint
from .models import ZERO, Hostel


def occupancy_rate(hostel: Hostel, on: date | None = None) -> float:
    """Fraction of beds occupied, 0.0 to 1.0."""
    if hostel.total_beds == 0:
        return 0.0
    return round(hostel.occupied_beds(on) / hostel.total_beds, 4)


def occupancy_by_floor(hostel: Hostel, on: date | None = None) -> dict[int, dict]:
    """Beds, occupied beds and rate per floor."""
    result: dict[int, dict] = {}
    for room in hostel.rooms.values():
        floor = result.setdefault(room.floor, {"beds": 0, "occupied": 0})
        floor["beds"] += room.capacity
        floor["occupied"] += room.capacity - len(hostel.free_beds(room.number, on))
    for floor in result.values():
        floor["rate"] = round(floor["occupied"] / floor["beds"], 4) if floor["beds"] else 0.0
    return dict(sorted(result.items()))


def revenue_summary(dues: list[Due], payments: list[Payment],
                    as_of: date | None = None) -> dict:
    """Expected vs collected revenue and the collection rate."""
    as_of = as_of or date.today()
    expected = sum((d.subtotal for d in dues), ZERO)
    collected = sum((amount_paid(d, payments) for d in dues), ZERO)
    outstanding = sum((balance(d, payments, as_of) for d in dues), ZERO)
    return {
        "expected": expected,
        "collected": collected,
        "outstanding": outstanding,
        "collection_rate": round(float(collected / expected), 4) if expected else 0.0,
        "dues_count": len(dues),
        "fully_paid": sum(1 for d in dues if balance(d, payments, as_of) == ZERO),
    }


def monthly_trend(dues: list[Due], payments: list[Payment]) -> list[dict]:
    """Expected/collected per month, oldest first."""
    months = sorted({d.month for d in dues})
    trend = []
    for month in months:
        month_dues = [d for d in dues if d.month == month]
        trend.append({
            "month": month,
            "expected": sum((d.subtotal for d in month_dues), ZERO),
            "collected": sum((amount_paid(d, payments) for d in month_dues), ZERO),
        })
    return trend


def top_complaint_categories(complaints: list[Complaint], limit: int = 5) -> list[tuple[str, int]]:
    counts = Counter(c.category.value for c in complaints)
    return counts.most_common(limit)


def average_resolution_hours(complaints: list[Complaint]) -> float | None:
    """Mean hours to resolve, or None when nothing is resolved yet."""
    hours = [c.resolution_hours for c in complaints if c.resolution_hours is not None]
    if not hours:
        return None
    return round(sum(hours) / len(hours), 2)


def sla_compliance_rate(complaints: list[Complaint]) -> float | None:
    """Share of resolved complaints that met their SLA deadline."""
    judged = [c.met_sla for c in complaints if c.met_sla is not None]
    if not judged:
        return None
    return round(sum(1 for met in judged if met) / len(judged), 4)


def forecast_next_month_revenue(hostel: Hostel, mess_fee: Decimal,
                                utilities_per_student: Decimal,
                                on: date | None = None) -> dict:
    """Expected next-month revenue if current occupancy holds.

    Waitlisted students are counted separately as upside if beds free up.
    """
    on = on or date.today()
    rent = ZERO
    mess = ZERO
    residents = 0
    for alloc in hostel.active_allocations(on):
        rent += hostel.rooms[alloc.room_number].rent_per_bed
        if hostel.students[alloc.student_id].mess_opt_in:
            mess += Decimal(mess_fee)
        residents += 1
    utilities = Decimal(utilities_per_student) * residents
    return {
        "residents": residents,
        "rent": rent,
        "mess": mess,
        "utilities": utilities,
        "total": rent + mess + utilities,
        "waitlisted": len(hostel.waitlist),
        "occupancy_rate": occupancy_rate(hostel, on),
    }


def dashboard_summary(hostel: Hostel, dues: list[Due], payments: list[Payment],
                      complaints: list[Complaint], as_of: date | None = None,
                      now: datetime | None = None) -> dict:
    """One dict with everything the dashboard/CLI headline needs."""
    as_of = as_of or date.today()
    now = now or datetime.now()
    revenue = revenue_summary(dues, payments, as_of)
    return {
        "hostel": hostel.name,
        "total_beds": hostel.total_beds,
        "occupied_beds": hostel.occupied_beds(as_of),
        "free_beds": hostel.total_beds - hostel.occupied_beds(as_of),
        "occupancy_rate": occupancy_rate(hostel, as_of),
        "waitlisted": len(hostel.waitlist),
        "expected_revenue": revenue["expected"],
        "collected_revenue": revenue["collected"],
        "outstanding": revenue["outstanding"],
        "collection_rate": revenue["collection_rate"],
        "open_complaints": sum(1 for c in complaints if c.status.value in ("open", "in_progress")),
        "overdue_complaints": sum(1 for c in complaints if c.is_overdue(now)),
        "top_complaint_categories": top_complaint_categories(complaints),
        "avg_resolution_hours": average_resolution_hours(complaints),
    }
