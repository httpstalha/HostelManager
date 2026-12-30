"""Complaints: categories, keyword priority, SLA deadlines and lifecycle.

Keyword matching covers English and Roman Urdu, because that is how
students actually write complaints on WhatsApp.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta
from enum import Enum


class Category(str, Enum):
    WATER = "water"
    ELECTRICITY = "electricity"
    WIFI = "wifi"
    CLEANING = "cleaning"
    MESS = "mess"
    OTHER = "other"


class Priority(str, Enum):
    URGENT = "urgent"
    HIGH = "high"
    MEDIUM = "medium"
    LOW = "low"


class Status(str, Enum):
    OPEN = "open"
    IN_PROGRESS = "in_progress"
    RESOLVED = "resolved"
    CLOSED = "closed"


SLA_HOURS: dict[Priority, int] = {
    Priority.URGENT: 4,
    Priority.HIGH: 12,
    Priority.MEDIUM: 48,
    Priority.LOW: 120,
}

_CATEGORY_KEYWORDS: dict[Category, tuple[str, ...]] = {
    Category.WATER: ("water", "pani", "paani", "tap", "nal", "motor", "tank", "leak", "geyser"),
    Category.ELECTRICITY: ("electricity", "bijli", "light", "fan", "pankha", "switch",
                           "socket", "ups", "generator", "ac ", "spark"),
    Category.WIFI: ("wifi", "wi-fi", "internet", "net ", "router", "signal"),
    Category.CLEANING: ("clean", "safai", "gandagi", "dustbin", "kachra", "bathroom ganda",
                        "washroom ganda"),
    Category.MESS: ("mess", "khana", "food", "roti", "daal", "chawal", "breakfast", "nashta"),
}

_URGENT_KEYWORDS = ("fire", "aag lag", "spark", "short circuit", "no water", "pani nahi",
                    "paani nahi", "bijli nahi", "no electricity", "overflow", "sewage",
                    "gutter", "locked inside", "band ho gaya")
_HIGH_KEYWORDS = ("leak", "not working", "band hai", "kharab", "broken", "toot", "no wifi",
                  "wifi nahi", "internet nahi", "fan nahi", "pankha nahi", "geyser")
_LOW_KEYWORDS = ("slow", "request", "suggestion", "kabhi kabhi", "sometimes", "minor")


def infer_category(text: str) -> Category:
    """Guess a complaint category from free text (English / Roman Urdu)."""
    lowered = f" {text.lower()} "
    best, best_hits = Category.OTHER, 0
    for category, keywords in _CATEGORY_KEYWORDS.items():
        hits = sum(1 for kw in keywords if kw in lowered)
        if hits > best_hits:
            best, best_hits = category, hits
    return best


def classify_priority(text: str) -> Priority:
    """Assign priority from urgency keywords in the complaint text."""
    lowered = text.lower()
    if any(kw in lowered for kw in _URGENT_KEYWORDS):
        return Priority.URGENT
    if any(kw in lowered for kw in _HIGH_KEYWORDS):
        return Priority.HIGH
    if any(kw in lowered for kw in _LOW_KEYWORDS):
        return Priority.LOW
    return Priority.MEDIUM


_ALLOWED_TRANSITIONS: dict[Status, set[Status]] = {
    Status.OPEN: {Status.IN_PROGRESS, Status.RESOLVED},
    Status.IN_PROGRESS: {Status.RESOLVED, Status.OPEN},
    Status.RESOLVED: {Status.CLOSED, Status.IN_PROGRESS},  # reopen if not fixed
    Status.CLOSED: set(),
}


@dataclass
class Complaint:
    """One maintenance/service complaint with an SLA deadline."""

    complaint_id: str
    student_id: str
    room_number: str
    title: str
    description: str = ""
    category: Category | None = None
    priority: Priority | None = None
    created_at: datetime | None = None
    status: Status = Status.OPEN
    resolved_at: datetime | None = None

    def __post_init__(self) -> None:
        if not self.title.strip():
            raise ValueError("complaint title is required")
        text = f"{self.title} {self.description}"
        if self.category is None:
            self.category = infer_category(text)
        if self.priority is None:
            self.priority = classify_priority(text)
        if self.created_at is None:
            self.created_at = datetime.now()

    @property
    def deadline(self) -> datetime:
        return self.created_at + timedelta(hours=SLA_HOURS[self.priority])

    def is_overdue(self, now: datetime | None = None) -> bool:
        now = now or datetime.now()
        return self.status in (Status.OPEN, Status.IN_PROGRESS) and now > self.deadline

    def hours_remaining(self, now: datetime | None = None) -> float:
        now = now or datetime.now()
        return round((self.deadline - now).total_seconds() / 3600, 2)

    @property
    def resolution_hours(self) -> float | None:
        if self.resolved_at is None:
            return None
        return round((self.resolved_at - self.created_at).total_seconds() / 3600, 2)

    @property
    def met_sla(self) -> bool | None:
        if self.resolved_at is None:
            return None
        return self.resolved_at <= self.deadline

    def transition(self, new_status: Status, at: datetime | None = None) -> "Complaint":
        """Move through the lifecycle, rejecting impossible jumps."""
        if new_status not in _ALLOWED_TRANSITIONS[self.status]:
            raise ValueError(f"cannot move complaint from {self.status.value} to {new_status.value}")
        at = at or datetime.now()
        self.status = new_status
        if new_status == Status.RESOLVED:
            self.resolved_at = at
        elif new_status == Status.IN_PROGRESS and self.resolved_at is not None:
            self.resolved_at = None  # reopened
        return self


def overdue_complaints(complaints: list[Complaint],
                       now: datetime | None = None) -> list[Complaint]:
    """Open complaints past their SLA deadline, most overdue first."""
    now = now or datetime.now()
    overdue = [c for c in complaints if c.is_overdue(now)]
    return sorted(overdue, key=lambda c: c.deadline)


def open_complaints(complaints: list[Complaint]) -> list[Complaint]:
    return [c for c in complaints if c.status in (Status.OPEN, Status.IN_PROGRESS)]
