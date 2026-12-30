"""Shared fixtures: a small hostel and the seeded demo state."""

from datetime import date
from decimal import Decimal

import pytest

from hostelmanager.models import Hostel, Preferences, Room, Student
from hostelmanager.sample import build_demo_state

START = date(2026, 12, 1)


def make_student(student_id="S1", name="Ali Khan", **kwargs):
    kwargs.setdefault("phone", "0300-1234567")
    return Student(student_id=student_id, name=name, **kwargs)


@pytest.fixture
def hostel():
    h = Hostel("Test Hostel")
    h.add_room(Room("101", 0, 2, Decimal("10000"), attached_bath=True, ac=False))
    h.add_room(Room("102", 0, 3, Decimal("14000"), attached_bath=True, ac=True))
    h.add_room(Room("201", 1, 4, Decimal("8000"), attached_bath=False, ac=False))
    return h


@pytest.fixture
def filled_hostel(hostel):
    for i in range(1, 6):
        hostel.add_student(make_student(f"S{i}", f"Student {i}"))
        hostel.allocate(f"S{i}", on=START)
    return hostel


@pytest.fixture
def demo():
    return build_demo_state()
