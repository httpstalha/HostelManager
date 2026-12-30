"""Core domain models: rooms, students, bed allocation and waitlist.

Pure standard library. Money is always :class:`decimal.Decimal`.
"""

from __future__ import annotations

import string
from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal

ZERO = Decimal("0")


def _parse_time(value: str) -> int:
    """Return minutes since midnight for an ``HH:MM`` string."""
    parts = value.strip().split(":")
    if len(parts) != 2:
        raise ValueError(f"invalid time {value!r}, expected HH:MM")
    hour, minute = int(parts[0]), int(parts[1])
    if not (0 <= hour <= 23 and 0 <= minute <= 59):
        raise ValueError(f"invalid time {value!r}")
    return hour * 60 + minute


@dataclass(frozen=True)
class Preferences:
    """Lifestyle preferences used for roommate compatibility scoring."""

    sleep_time: str = "23:00"
    study_hours: float = 4.0
    smoking: bool = False
    cleanliness: int = 3  # 1 (relaxed) .. 5 (very tidy)

    def __post_init__(self) -> None:
        _parse_time(self.sleep_time)
        if self.study_hours < 0:
            raise ValueError("study_hours cannot be negative")
        if not 1 <= self.cleanliness <= 5:
            raise ValueError("cleanliness must be between 1 and 5")


def compatibility_score(a: Preferences, b: Preferences) -> float:
    """Score how well two residents would share a room, 0 (bad) to 100."""
    sleep_diff = abs(_parse_time(a.sleep_time) - _parse_time(b.sleep_time))
    sleep_diff = min(sleep_diff, 24 * 60 - sleep_diff)  # circular clock
    sleep_penalty = min(35.0, sleep_diff / 60.0 * 10.0)
    study_penalty = min(25.0, abs(a.study_hours - b.study_hours) * 5.0)
    smoking_penalty = 25.0 if a.smoking != b.smoking else 0.0
    cleanliness_penalty = abs(a.cleanliness - b.cleanliness) * 3.75
    score = 100.0 - sleep_penalty - study_penalty - smoking_penalty - cleanliness_penalty
    return round(max(0.0, min(100.0, score)), 2)


@dataclass
class Room:
    """A hostel room. Rent is charged per bed, per month."""

    number: str
    floor: int
    capacity: int
    rent_per_bed: Decimal
    attached_bath: bool = False
    ac: bool = False

    def __post_init__(self) -> None:
        if not self.number.strip():
            raise ValueError("room number is required")
        if self.capacity <= 0:
            raise ValueError("room capacity must be positive")
        if self.rent_per_bed < ZERO:
            raise ValueError("rent_per_bed cannot be negative")
        self.rent_per_bed = Decimal(self.rent_per_bed)

    @property
    def bed_labels(self) -> list[str]:
        """Bed labels such as ``A``, ``B``, ``C`` for each bed in the room."""
        return [f"{self.number}-{string.ascii_uppercase[i]}" for i in range(self.capacity)]


@dataclass
class Student:
    """A hostel resident (or applicant waiting for a bed)."""

    student_id: str
    name: str
    phone: str
    university: str = ""
    check_in: date | None = None
    check_out: date | None = None
    guardian_name: str = ""
    guardian_phone: str = ""
    cnic: str = ""  # optional; store only if the hostel really needs it
    preferences: Preferences = field(default_factory=Preferences)
    mess_opt_in: bool = True
    security_deposit: Decimal = ZERO

    def __post_init__(self) -> None:
        if not self.student_id.strip():
            raise ValueError("student_id is required")
        if not self.name.strip():
            raise ValueError("student name is required")
        if not self.phone.strip():
            raise ValueError("student phone is required")
        if self.check_in and self.check_out and self.check_out < self.check_in:
            raise ValueError("check_out cannot be before check_in")
        if self.security_deposit < ZERO:
            raise ValueError("security_deposit cannot be negative")
        self.security_deposit = Decimal(self.security_deposit)

    @property
    def is_resident(self) -> bool:
        """True while the student has checked in and not yet checked out."""
        return self.check_in is not None and self.check_out is None


@dataclass
class Allocation:
    """One student occupying one bed from ``start_date``."""

    student_id: str
    room_number: str
    bed_label: str
    start_date: date
    end_date: date | None = None

    def is_active(self, on: date | None = None) -> bool:
        """Active from check-in until (not including) the checkout date."""
        on = on or date.today()
        return self.start_date <= on and (self.end_date is None or on < self.end_date)


@dataclass
class WaitlistEntry:
    """A student waiting for a bed, optionally with amenity preferences."""

    student_id: str
    requested_on: date
    preferred_ac: bool = False
    preferred_attached_bath: bool = False


class Hostel:
    """In-memory hostel: rooms, students, allocations and a waitlist."""

    def __init__(self, name: str = "Hostel") -> None:
        self.name = name
        self.rooms: dict[str, Room] = {}
        self.students: dict[str, Student] = {}
        self.allocations: list[Allocation] = []
        self.waitlist: list[WaitlistEntry] = []

    # -- registration -----------------------------------------------------
    def add_room(self, room: Room) -> Room:
        if room.number in self.rooms:
            raise ValueError(f"room {room.number} already exists")
        self.rooms[room.number] = room
        return room

    def add_student(self, student: Student) -> Student:
        if student.student_id in self.students:
            raise ValueError(f"student {student.student_id} already exists")
        self.students[student.student_id] = student
        return student

    # -- occupancy --------------------------------------------------------
    def active_allocations(self, on: date | None = None) -> list[Allocation]:
        return [a for a in self.allocations if a.is_active(on)]

    def room_occupants(self, room_number: str, on: date | None = None) -> list[Student]:
        return [
            self.students[a.student_id]
            for a in self.active_allocations(on)
            if a.room_number == room_number
        ]

    def free_beds(self, room_number: str, on: date | None = None) -> list[str]:
        """Beds not reserved on/after ``on`` (future check-ins still hold a bed)."""
        on = on or date.today()
        room = self.rooms[room_number]
        taken = {
            a.bed_label for a in self.allocations
            if a.room_number == room_number and (a.end_date is None or a.end_date > on)
        }
        return [label for label in room.bed_labels if label not in taken]

    @property
    def total_beds(self) -> int:
        return sum(room.capacity for room in self.rooms.values())

    def occupied_beds(self, on: date | None = None) -> int:
        return len(self.active_allocations(on))

    def allocation_for(self, student_id: str, on: date | None = None) -> Allocation | None:
        for alloc in self.active_allocations(on):
            if alloc.student_id == student_id:
                return alloc
        return None

    # -- allocation -------------------------------------------------------
    def suggest_rooms(self, student_id: str, on: date | None = None,
                      limit: int = 5) -> list[tuple[Room, float]]:
        """Rank rooms with a free bed by roommate compatibility (best first).

        Empty rooms get a neutral 70 so partly-filled compatible rooms win,
        which keeps whole rooms free for groups.
        """
        student = self.students[student_id]
        ranked: list[tuple[Room, float]] = []
        for room in self.rooms.values():
            if not self.free_beds(room.number, on):
                continue
            occupants = self.room_occupants(room.number, on)
            if occupants:
                score = sum(
                    compatibility_score(student.preferences, o.preferences)
                    for o in occupants
                ) / len(occupants)
            else:
                score = 70.0
            ranked.append((room, round(score, 2)))
        ranked.sort(key=lambda item: (-item[1], item[0].number))
        return ranked[:limit]

    def allocate(self, student_id: str, room_number: str | None = None,
                 on: date | None = None, preferred_ac: bool = False,
                 preferred_attached_bath: bool = False) -> Allocation | WaitlistEntry:
        """Give the student a bed, or waitlist them when nothing fits.

        With ``room_number`` the bed must be in that room; without it the
        best-scoring compatible room (honouring amenity preferences) is used.
        """
        on = on or date.today()
        student = self.students[student_id]
        if any(a.student_id == student_id and (a.end_date is None or a.end_date > on)
               for a in self.allocations):
            raise ValueError(f"student {student_id} already has a bed")
        if any(w.student_id == student_id for w in self.waitlist):
            raise ValueError(f"student {student_id} is already on the waitlist")

        chosen: Room | None = None
        if room_number is not None:
            room = self.rooms[room_number]
            if self.free_beds(room_number, on):
                chosen = room
        else:
            for room, _score in self.suggest_rooms(student_id, on, limit=len(self.rooms)):
                if preferred_ac and not room.ac:
                    continue
                if preferred_attached_bath and not room.attached_bath:
                    continue
                chosen = room
                break

        if chosen is None:
            entry = WaitlistEntry(student_id, on, preferred_ac, preferred_attached_bath)
            self.waitlist.append(entry)
            return entry

        bed = self.free_beds(chosen.number, on)[0]
        allocation = Allocation(student_id, chosen.number, bed, on)
        self.allocations.append(allocation)
        if student.check_in is None:
            student.check_in = on
        student.check_out = None
        return allocation

    def checkout(self, student_id: str, on: date | None = None) -> list[Allocation]:
        """Check a student out, free the bed and promote the waitlist.

        Returns the new allocations created from the waitlist (maybe empty).
        """
        on = on or date.today()
        student = self.students[student_id]
        allocation = self.allocation_for(student_id, on)
        if allocation is None:
            raise ValueError(f"student {student_id} has no active bed")
        allocation.end_date = on
        student.check_out = on
        return self.promote_waitlist(on)

    def promote_waitlist(self, on: date | None = None) -> list[Allocation]:
        """Allocate beds to waitlisted students (FIFO) while beds are free."""
        on = on or date.today()
        promoted: list[Allocation] = []
        remaining: list[WaitlistEntry] = []
        for entry in self.waitlist:
            # Temporarily lift the entry so allocate() does not reject it.
            self.waitlist = [w for w in self.waitlist if w is not entry]
            result = self.allocate(
                entry.student_id, on=on,
                preferred_ac=entry.preferred_ac,
                preferred_attached_bath=entry.preferred_attached_bath,
            )
            if isinstance(result, Allocation):
                promoted.append(result)
            else:
                # allocate() re-appended a fresh entry; keep original order.
                self.waitlist = [w for w in self.waitlist if w.student_id != entry.student_id]
                remaining.append(entry)
        self.waitlist = remaining + self.waitlist
        return promoted
