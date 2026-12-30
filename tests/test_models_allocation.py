"""Rooms, students, compatibility, allocation and waitlist behaviour."""

from datetime import date
from decimal import Decimal

import pytest

from conftest import START, make_student
from hostelmanager.models import (
    Allocation,
    Hostel,
    Preferences,
    Room,
    Student,
    WaitlistEntry,
    compatibility_score,
)


def test_room_bed_labels():
    room = Room("101", 0, 3, Decimal("10000"))
    assert room.bed_labels == ["101-A", "101-B", "101-C"]


@pytest.mark.parametrize("kwargs", [
    {"number": "", "floor": 0, "capacity": 2, "rent_per_bed": Decimal("1")},
    {"number": "1", "floor": 0, "capacity": 0, "rent_per_bed": Decimal("1")},
    {"number": "1", "floor": 0, "capacity": -1, "rent_per_bed": Decimal("1")},
    {"number": "1", "floor": 0, "capacity": 2, "rent_per_bed": Decimal("-5")},
])
def test_room_validation(kwargs):
    with pytest.raises(ValueError):
        Room(**kwargs)


@pytest.mark.parametrize("kwargs", [
    {"student_id": "", "name": "Ali", "phone": "03"},
    {"student_id": "S1", "name": " ", "phone": "03"},
    {"student_id": "S1", "name": "Ali", "phone": ""},
    {"student_id": "S1", "name": "Ali", "phone": "03", "security_deposit": Decimal("-1")},
])
def test_student_validation(kwargs):
    with pytest.raises(ValueError):
        Student(**kwargs)


def test_student_checkout_before_checkin_rejected():
    with pytest.raises(ValueError):
        make_student(check_in=date(2026, 12, 10), check_out=date(2026, 12, 1))


def test_student_is_resident():
    assert not make_student().is_resident
    assert make_student(check_in=START).is_resident
    assert not make_student(check_in=START, check_out=date(2026, 12, 20)).is_resident


@pytest.mark.parametrize("kwargs", [
    {"sleep_time": "25:00"}, {"sleep_time": "abc"}, {"study_hours": -1},
    {"cleanliness": 0}, {"cleanliness": 6},
])
def test_preferences_validation(kwargs):
    with pytest.raises(ValueError):
        Preferences(**kwargs)


def test_compatibility_identical_is_100():
    prefs = Preferences(sleep_time="23:00", study_hours=5, cleanliness=4)
    assert compatibility_score(prefs, prefs) == 100


def test_compatibility_smoking_mismatch_penalised():
    smoker = Preferences(smoking=True)
    non_smoker = Preferences(smoking=False)
    assert compatibility_score(smoker, non_smoker) == 75


def test_compatibility_sleep_wraparound():
    # 23:30 and 00:30 are one hour apart on a circular clock, not 23.
    a = Preferences(sleep_time="23:30")
    b = Preferences(sleep_time="00:30")
    assert compatibility_score(a, b) == 90


def test_compatibility_bounds():
    a = Preferences(sleep_time="21:00", study_hours=10, smoking=True, cleanliness=5)
    b = Preferences(sleep_time="03:00", study_hours=0, smoking=False, cleanliness=1)
    assert 0 <= compatibility_score(a, b) < 30


def test_duplicate_room_rejected(hostel):
    with pytest.raises(ValueError):
        hostel.add_room(Room("101", 0, 2, Decimal("9000")))


def test_duplicate_student_rejected(hostel):
    hostel.add_student(make_student())
    with pytest.raises(ValueError):
        hostel.add_student(make_student())


def test_total_beds(hostel):
    assert hostel.total_beds == 9


def test_allocate_specific_room(hostel):
    hostel.add_student(make_student())
    result = hostel.allocate("S1", room_number="201", on=START)
    assert isinstance(result, Allocation)
    assert result.room_number == "201" and result.bed_label == "201-A"
    assert hostel.students["S1"].check_in == START


def test_allocate_picks_best_compatible_room(hostel):
    early = Preferences(sleep_time="22:00", study_hours=6, cleanliness=5)
    hostel.add_student(make_student("S1", preferences=early))
    hostel.allocate("S1", room_number="101", on=START)
    hostel.add_student(make_student("S2", preferences=early))
    result = hostel.allocate("S2", on=START)
    assert result.room_number == "101"  # perfect roommate match beats empty rooms


def test_allocate_respects_ac_preference(hostel):
    hostel.add_student(make_student())
    result = hostel.allocate("S1", on=START, preferred_ac=True)
    assert hostel.rooms[result.room_number].ac


def test_allocate_respects_attached_bath_preference(hostel):
    hostel.add_student(make_student())
    result = hostel.allocate("S1", on=START, preferred_attached_bath=True)
    assert hostel.rooms[result.room_number].attached_bath


def test_capacity_enforced_with_waitlist():
    h = Hostel()
    h.add_room(Room("101", 0, 1, Decimal("10000")))
    h.add_student(make_student("S1"))
    h.add_student(make_student("S2", "Bilal Ahmed"))
    assert isinstance(h.allocate("S1", on=START), Allocation)
    assert isinstance(h.allocate("S2", on=START), WaitlistEntry)
    assert h.occupied_beds(START) == 1
    assert len(h.waitlist) == 1


def test_full_specific_room_waitlists_even_if_other_rooms_free(hostel):
    for i in range(1, 4):
        hostel.add_student(make_student(f"S{i}", f"Student {i}"))
    hostel.allocate("S1", room_number="101", on=START)
    hostel.allocate("S2", room_number="101", on=START)
    result = hostel.allocate("S3", room_number="101", on=START)
    assert isinstance(result, WaitlistEntry)


def test_double_allocation_rejected(hostel):
    hostel.add_student(make_student())
    hostel.allocate("S1", on=START)
    with pytest.raises(ValueError):
        hostel.allocate("S1", on=START)


def test_double_waitlist_rejected():
    h = Hostel()
    h.add_room(Room("101", 0, 1, Decimal("10000")))
    h.add_student(make_student("S1"))
    h.add_student(make_student("S2", "Bilal Ahmed"))
    h.allocate("S1", on=START)
    h.allocate("S2", on=START)
    with pytest.raises(ValueError):
        h.allocate("S2", on=START)


def test_checkout_promotes_waitlist_fifo():
    h = Hostel()
    h.add_room(Room("101", 0, 1, Decimal("10000")))
    for i in range(1, 4):
        h.add_student(make_student(f"S{i}", f"Student {i}"))
        h.allocate(f"S{i}", on=START)
    promoted = h.checkout("S1", on=date(2026, 12, 10))
    assert [p.student_id for p in promoted] == ["S2"]
    assert [w.student_id for w in h.waitlist] == ["S3"]
    assert h.students["S1"].check_out == date(2026, 12, 10)


def test_checkout_without_bed_rejected(hostel):
    hostel.add_student(make_student())
    with pytest.raises(ValueError):
        hostel.checkout("S1", on=START)


def test_waitlist_amenity_preference_blocks_promotion():
    h = Hostel()
    h.add_room(Room("101", 0, 1, Decimal("10000"), ac=False))
    h.add_room(Room("102", 0, 1, Decimal("15000"), ac=True))
    h.add_student(make_student("S1"))
    h.add_student(make_student("S2", "Bilal Ahmed"))
    h.add_student(make_student("S3", "Usman Ali"))
    h.allocate("S1", room_number="101", on=START)
    h.allocate("S2", room_number="102", on=START)
    h.allocate("S3", on=START, preferred_ac=True)  # waitlisted, wants AC
    promoted = h.checkout("S1", on=date(2026, 12, 10))  # non-AC bed frees up
    assert promoted == []
    assert len(h.waitlist) == 1


def test_suggest_rooms_excludes_full_and_ranks(hostel):
    hostel.add_student(make_student("S1"))
    hostel.allocate("S1", room_number="101", on=START)
    hostel.add_student(make_student("S2", "Bilal Ahmed"))
    hostel.allocate("S2", room_number="101", on=START)
    hostel.add_student(make_student("S3", "Usman Ali"))
    suggestions = hostel.suggest_rooms("S3", on=START)
    assert all(room.number != "101" for room, _ in suggestions)
    scores = [score for _room, score in suggestions]
    assert scores == sorted(scores, reverse=True)


def test_room_occupants_and_free_beds(filled_hostel):
    occupants = filled_hostel.room_occupants("101", START)
    assert len(occupants) == 2
    assert filled_hostel.free_beds("101", START) == []
    assert len(filled_hostel.free_beds("201", START)) >= 1


def test_allocation_active_window():
    alloc = Allocation("S1", "101", "101-A", START, end_date=date(2026, 12, 20))
    assert alloc.is_active(START)
    assert alloc.is_active(date(2026, 12, 19))
    assert not alloc.is_active(date(2026, 12, 20))  # checkout day: bed is free
    assert not alloc.is_active(date(2026, 11, 30))


def test_future_checkin_still_holds_bed():
    h = Hostel()
    h.add_room(Room("101", 0, 1, Decimal("10000")))
    h.add_student(make_student("S1"))
    h.add_student(make_student("S2", "Bilal Ahmed"))
    h.allocate("S1", on=date(2026, 12, 20))  # future check-in
    result = h.allocate("S2", on=START)  # earlier date must not steal the bed
    assert isinstance(result, WaitlistEntry)
