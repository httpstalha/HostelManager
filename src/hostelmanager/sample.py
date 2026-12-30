"""Seeded synthetic sample data — clearly fake names, phones and CNICs.

Used by the API, CLI, dashboard, eval and tests so everything runs offline
with realistic Pakistani hostel data. No real personal data anywhere.
"""

from __future__ import annotations

import random
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from decimal import Decimal

from .billing import Due, Payment, generate_monthly_dues, record_payment
from .complaints import Complaint, Status
from .models import Hostel, Preferences, Room, Student
from .operations import LeaveBook, LeaveRequest, Visitor, VisitorLog, default_menu

FIRST_NAMES = ["Ali", "Ahmed", "Usman", "Bilal", "Hassan", "Hamza", "Talha", "Abdullah",
               "Zain", "Fahad", "Shahid", "Imran", "Asad", "Waqas", "Danish", "Arslan",
               "Fatima", "Ayesha", "Maryam", "Zainab", "Hira", "Mahnoor", "Iqra", "Noor"]
LAST_NAMES = ["Khan", "Ahmed", "Ali", "Hussain", "Malik", "Chaudhry", "Raza", "Iqbal",
              "Shah", "Butt", "Sheikh", "Qureshi", "Aslam", "Nawaz", "Siddiqui", "Farooq"]
UNIVERSITIES = [
    "Islamia University of Bahawalpur", "University of the Punjab, Lahore",
    "UET Lahore", "COMSATS Islamabad", "FAST-NUCES Lahore", "Quaid-i-Azam University",
    "University of Karachi", "Bahauddin Zakariya University, Multan",
    "Government College University, Lahore", "NED University, Karachi",
]
CITIES = ["Bahawalpur", "Lahore", "Multan", "Karachi", "Islamabad", "Faisalabad",
          "Rawalpindi", "Peshawar", "Quetta", "Sialkot"]

MESS_FEE = Decimal("9000")
UTILITIES_TOTAL = Decimal("48000")
SAMPLE_MONTH = "2026-12"
SAMPLE_AS_OF = date(2026, 12, 15)


def generate_rooms(n_rooms: int = 12, seed: int = 42) -> list[Room]:
    """Deterministic rooms across floors with varied capacity/amenities."""
    rng = random.Random(seed)
    rooms = []
    for index in range(n_rooms):
        floor = index // 4
        capacity = rng.choice([2, 3, 3, 4])
        ac = rng.random() < 0.35
        attached = rng.random() < 0.5
        rent = Decimal(9000 + capacity * -500 + (4000 if ac else 0) + (1500 if attached else 0))
        rooms.append(Room(
            number=f"{floor + 1}{index % 4 + 1:02d}",
            floor=floor,
            capacity=capacity,
            rent_per_bed=rent,
            attached_bath=attached,
            ac=ac,
        ))
    return rooms


def generate_students(n_students: int = 30, seed: int = 42) -> list[Student]:
    """Deterministic synthetic students (fake 03xx numbers, no real CNICs)."""
    rng = random.Random(seed + 1)
    students = []
    for index in range(n_students):
        name = f"{rng.choice(FIRST_NAMES)} {rng.choice(LAST_NAMES)}"
        students.append(Student(
            student_id=f"STU-{index + 1:03d}",
            name=name,
            phone=f"03{rng.randint(0, 4)}{rng.randint(0, 9)}-{rng.randint(1000000, 9999999)}",
            university=rng.choice(UNIVERSITIES),
            guardian_name=f"{rng.choice(FIRST_NAMES)} {rng.choice(LAST_NAMES)}",
            guardian_phone=f"03{rng.randint(0, 4)}{rng.randint(0, 9)}-{rng.randint(1000000, 9999999)}",
            preferences=Preferences(
                sleep_time=rng.choice(["22:00", "23:00", "23:30", "00:00", "01:00"]),
                study_hours=rng.choice([2, 3, 4, 5, 6, 8]),
                smoking=rng.random() < 0.15,
                cleanliness=rng.randint(1, 5),
            ),
            mess_opt_in=rng.random() < 0.85,
            security_deposit=Decimal("15000"),
        ))
    return students


def generate_sample_hostel(seed: int = 42, n_rooms: int = 12,
                           n_students: int = 36) -> Hostel:
    """A hostel with most beds filled and the overflow on the waitlist."""
    hostel = Hostel(name="Al-Noor Boys Hostel (sample)")
    for room in generate_rooms(n_rooms, seed):
        hostel.add_room(room)
    start = date(2026, 9, 1)
    for index, student in enumerate(generate_students(n_students, seed)):
        hostel.add_student(student)
        hostel.allocate(student.student_id, on=start + timedelta(days=index % 20))
    return hostel


@dataclass
class DemoState:
    """Everything the API/CLI/dashboard need, seeded in memory."""

    hostel: Hostel
    dues: list[Due] = field(default_factory=list)
    payments: list[Payment] = field(default_factory=list)
    complaints: list[Complaint] = field(default_factory=list)
    visitors: VisitorLog = field(default_factory=VisitorLog)
    leaves: LeaveBook = field(default_factory=LeaveBook)
    menu: dict = field(default_factory=default_menu)
    mess_fee: Decimal = MESS_FEE
    as_of: date = SAMPLE_AS_OF


def build_demo_state(seed: int = 42) -> DemoState:
    """Seeded demo: hostel + dues + partial payments + complaints + gate log."""
    hostel = generate_sample_hostel(seed=seed)
    dues = generate_monthly_dues(hostel, SAMPLE_MONTH, MESS_FEE, UTILITIES_TOTAL)
    payments: list[Payment] = []
    rng = random.Random(seed + 2)
    for due in dues:
        roll = rng.random()
        if roll < 0.55:  # paid in full, on time
            record_payment(payments, due, due.subtotal,
                           date(2026, 12, rng.randint(1, 9)), method="easypaisa")
        elif roll < 0.8:  # partial payment
            record_payment(payments, due, (due.subtotal // 2),
                           date(2026, 12, rng.randint(5, 12)), method="cash")
        # rest unpaid -> late fee / arrears territory

    residents = [hostel.students[a.student_id] for a in hostel.active_allocations(SAMPLE_AS_OF)]
    complaint_texts = [
        ("Room mein pani nahi aa raha", "Subah se tap band hai, motor check karein"),
        ("Wifi slow hai", "Internet speed bohat kam hai, online class nahi ho rahi"),
        ("Pankha kharab hai", "Fan band hai, garmi bohat hai"),
        ("Mess ka khana thanda tha", "Dinner mein roti thandi mili"),
        ("Washroom ganda hai", "Safai nahi hui do din se"),
        ("Bijli nahi hai room mein", "Switch se spark bhi aya tha"),
    ]
    complaints: list[Complaint] = []
    for index, (title, description) in enumerate(complaint_texts):
        student = residents[index % len(residents)]
        alloc = hostel.allocation_for(student.student_id, SAMPLE_AS_OF)
        complaint = Complaint(
            complaint_id=f"CMP-{index + 1:03d}",
            student_id=student.student_id,
            room_number=alloc.room_number if alloc else "-",
            title=title,
            description=description,
            created_at=datetime(2026, 12, 12, 9, 0) + timedelta(hours=index * 7),
        )
        if index in (3, 4):
            complaint.transition(Status.IN_PROGRESS, at=complaint.created_at + timedelta(hours=2))
            complaint.transition(Status.RESOLVED, at=complaint.created_at + timedelta(hours=20))
        complaints.append(complaint)

    visitors = VisitorLog()
    if residents:
        visitors.check_in(Visitor(
            visitor_id="VIS-001", name="Sample Visitor", host_student_id=residents[0].student_id,
            check_in=datetime(2026, 12, 15, 16, 0), relation="cousin", phone="0300-0000000",
        ))
        past = Visitor(
            visitor_id="VIS-002", name="Sample Guest", host_student_id=residents[1].student_id,
            check_in=datetime(2026, 12, 14, 15, 0), relation="friend",
        )
        visitors.check_in(past)
        visitors.check_out("VIS-002", at=datetime(2026, 12, 14, 17, 30))

    leaves = LeaveBook()
    if len(residents) > 2:
        leaves.add(LeaveRequest(
            request_id="LV-001", student_id=residents[2].student_id,
            from_date=date(2026, 12, 20), to_date=date(2026, 12, 24),
            reason="Ghar jana hai", destination="Bahawalpur",
        ))
        leaves.add(LeaveRequest(
            request_id="LV-002", student_id=residents[3].student_id,
            from_date=date(2026, 12, 14), to_date=date(2026, 12, 16),
            reason="Family function", destination="Multan",
        ))
        leaves.approve("LV-002")

    return DemoState(hostel=hostel, dues=dues, payments=payments,
                     complaints=complaints, visitors=visitors, leaves=leaves)
