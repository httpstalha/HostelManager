"""Day-to-day operations: mess menu/costs, visitors and leave requests."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, datetime, time
from decimal import Decimal
from enum import Enum

from .billing import money
from .models import ZERO, Student

WEEKDAYS = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"]


def default_menu() -> dict[str, dict[str, str]]:
    """A typical Pakistani hostel weekly mess menu (editable)."""
    return {
        "Monday": {"breakfast": "Paratha + chai", "lunch": "Daal chawal", "dinner": "Chicken karahi + roti"},
        "Tuesday": {"breakfast": "Anda paratha", "lunch": "Sabzi + roti", "dinner": "Daal mash + roti"},
        "Wednesday": {"breakfast": "Halwa puri", "lunch": "Chicken pulao", "dinner": "Aloo gosht + roti"},
        "Thursday": {"breakfast": "Paratha + chai", "lunch": "Channay chawal", "dinner": "Mix sabzi + roti"},
        "Friday": {"breakfast": "Anda paratha", "lunch": "Chicken biryani", "dinner": "Daal fry + roti"},
        "Saturday": {"breakfast": "Paratha + chai", "lunch": "Aloo paratha + dahi", "dinner": "Chicken qorma + roti"},
        "Sunday": {"breakfast": "Halwa puri", "lunch": "Sabzi pulao", "dinner": "Daal chawal"},
    }


def validate_menu(menu: dict[str, dict[str, str]]) -> list[str]:
    """Return problems with a weekly menu (empty list means valid)."""
    problems: list[str] = []
    for day in WEEKDAYS:
        if day not in menu:
            problems.append(f"missing menu for {day}")
            continue
        for meal in ("breakfast", "lunch", "dinner"):
            if not menu[day].get(meal, "").strip():
                problems.append(f"missing {meal} for {day}")
    for day in menu:
        if day not in WEEKDAYS:
            problems.append(f"unknown day {day!r}")
    return problems


def mess_members(students: list[Student]) -> list[Student]:
    """Students currently opted in to the mess."""
    return [s for s in students if s.mess_opt_in and s.check_out is None]


def split_mess_cost(total_cost: Decimal, students: list[Student],
                    days_present: dict[str, int] | None = None) -> dict[str, Decimal]:
    """Split the monthly mess bill between opted-in students.

    With ``days_present`` the split is proportional to days actually eaten;
    otherwise everyone pays an equal share. Rounding remainder is assigned
    to the first student so shares always sum to the total.
    """
    members = mess_members(students)
    if not members:
        return {}
    total_cost = money(total_cost)
    if days_present:
        weights = {s.student_id: max(0, days_present.get(s.student_id, 0)) for s in members}
        total_weight = sum(weights.values())
        if total_weight == 0:
            raise ValueError("days_present total cannot be zero")
        shares = {
            sid: money(total_cost * Decimal(weight) / Decimal(total_weight))
            for sid, weight in weights.items()
        }
    else:
        share = money(total_cost / len(members))
        shares = {s.student_id: share for s in members}
    remainder = total_cost - sum(shares.values(), ZERO)
    first = sorted(shares)[0]
    shares[first] += remainder
    return shares


@dataclass
class Visitor:
    """One visitor entry in the gate register."""

    visitor_id: str
    name: str
    host_student_id: str
    check_in: datetime
    relation: str = ""
    phone: str = ""
    check_out: datetime | None = None

    def __post_init__(self) -> None:
        if not self.name.strip():
            raise ValueError("visitor name is required")
        if self.check_out and self.check_out < self.check_in:
            raise ValueError("visitor check_out cannot be before check_in")

    @property
    def is_inside(self) -> bool:
        return self.check_out is None

    def duration_hours(self, now: datetime | None = None) -> float:
        end = self.check_out or now or datetime.now()
        return round((end - self.check_in).total_seconds() / 3600, 2)

    def is_overstay(self, now: datetime | None = None, max_hours: float = 4.0,
                    curfew: time = time(22, 0)) -> bool:
        """True if still inside past the max stay or past the night curfew."""
        if self.check_out is not None:
            return False
        now = now or datetime.now()
        if self.duration_hours(now) > max_hours:
            return True
        return now.time() > curfew and self.check_in.date() <= now.date()


class VisitorLog:
    """Gate register: who is inside, who overstayed."""

    def __init__(self) -> None:
        self.visitors: list[Visitor] = []

    def check_in(self, visitor: Visitor) -> Visitor:
        if any(v.visitor_id == visitor.visitor_id for v in self.visitors):
            raise ValueError(f"visitor {visitor.visitor_id} already logged")
        self.visitors.append(visitor)
        return visitor

    def check_out(self, visitor_id: str, at: datetime | None = None) -> Visitor:
        for visitor in self.visitors:
            if visitor.visitor_id == visitor_id:
                if visitor.check_out is not None:
                    raise ValueError(f"visitor {visitor_id} already checked out")
                visitor.check_out = at or datetime.now()
                return visitor
        raise KeyError(f"unknown visitor {visitor_id}")

    def currently_inside(self) -> list[Visitor]:
        return [v for v in self.visitors if v.is_inside]

    def overstays(self, now: datetime | None = None, max_hours: float = 4.0) -> list[Visitor]:
        return [v for v in self.visitors if v.is_overstay(now, max_hours)]

    def visits_for(self, student_id: str) -> list[Visitor]:
        return [v for v in self.visitors if v.host_student_id == student_id]


class LeaveStatus(str, Enum):
    PENDING = "pending"
    APPROVED = "approved"
    REJECTED = "rejected"


@dataclass
class LeaveRequest:
    """Gate-pass / leave request needing warden approval."""

    request_id: str
    student_id: str
    from_date: date
    to_date: date
    reason: str = ""
    destination: str = ""
    status: LeaveStatus = LeaveStatus.PENDING
    decided_by: str = ""

    def __post_init__(self) -> None:
        if self.to_date < self.from_date:
            raise ValueError("to_date cannot be before from_date")

    @property
    def days(self) -> int:
        return (self.to_date - self.from_date).days + 1

    def overlaps(self, other: "LeaveRequest") -> bool:
        return (
            self.student_id == other.student_id
            and self.from_date <= other.to_date
            and other.from_date <= self.to_date
        )

    def approve(self, decided_by: str = "warden") -> "LeaveRequest":
        if self.status != LeaveStatus.PENDING:
            raise ValueError(f"request already {self.status.value}")
        self.status = LeaveStatus.APPROVED
        self.decided_by = decided_by
        return self

    def reject(self, decided_by: str = "warden") -> "LeaveRequest":
        if self.status != LeaveStatus.PENDING:
            raise ValueError(f"request already {self.status.value}")
        self.status = LeaveStatus.REJECTED
        self.decided_by = decided_by
        return self

    def is_away_on(self, day: date) -> bool:
        return self.status == LeaveStatus.APPROVED and self.from_date <= day <= self.to_date


@dataclass
class LeaveBook:
    """All leave requests, with overlap protection on approval."""

    requests: list[LeaveRequest] = field(default_factory=list)

    def add(self, request: LeaveRequest) -> LeaveRequest:
        if any(r.request_id == request.request_id for r in self.requests):
            raise ValueError(f"request {request.request_id} already exists")
        self.requests.append(request)
        return request

    def approve(self, request_id: str, decided_by: str = "warden") -> LeaveRequest:
        request = self._get(request_id)
        for other in self.requests:
            if other is not request and other.status == LeaveStatus.APPROVED \
                    and request.overlaps(other):
                raise ValueError("overlaps an already approved leave for this student")
        return request.approve(decided_by)

    def reject(self, request_id: str, decided_by: str = "warden") -> LeaveRequest:
        return self._get(request_id).reject(decided_by)

    def pending(self) -> list[LeaveRequest]:
        return [r for r in self.requests if r.status == LeaveStatus.PENDING]

    def away_on(self, day: date) -> list[str]:
        """Student ids away on approved leave that day."""
        return [r.student_id for r in self.requests if r.is_away_on(day)]

    def _get(self, request_id: str) -> LeaveRequest:
        for request in self.requests:
            if request.request_id == request_id:
                return request
        raise KeyError(f"unknown leave request {request_id}")
