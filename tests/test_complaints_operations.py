"""Complaints (category/priority/SLA/lifecycle), mess, visitors, leave."""

from datetime import date, datetime, time, timedelta
from decimal import Decimal

import pytest

from conftest import make_student
from hostelmanager.complaints import (
    SLA_HOURS,
    Category,
    Complaint,
    Priority,
    Status,
    classify_priority,
    infer_category,
    open_complaints,
    overdue_complaints,
)
from hostelmanager.operations import (
    LeaveBook,
    LeaveRequest,
    LeaveStatus,
    Visitor,
    VisitorLog,
    default_menu,
    mess_members,
    split_mess_cost,
    validate_menu,
)

CREATED = datetime(2026, 12, 12, 9, 0)


def make_complaint(**kwargs):
    defaults = dict(complaint_id="CMP-001", student_id="S1", room_number="101",
                    title="Wifi slow hai", created_at=CREATED)
    defaults.update(kwargs)
    return Complaint(**defaults)


@pytest.mark.parametrize("text,category", [
    ("Room mein pani nahi aa raha", Category.WATER),
    ("Bijli bar bar ja rahi hai", Category.ELECTRICITY),
    ("wifi disconnect ho raha hai", Category.WIFI),
    ("Washroom ganda hai, safai chahiye", Category.CLEANING),
    ("Mess ka khana thanda tha", Category.MESS),
    ("Room ki khirki ka parda phata hai", Category.OTHER),
])
def test_infer_category(text, category):
    assert infer_category(text) == category


@pytest.mark.parametrize("text,priority", [
    ("Pani nahi aa raha subah se", Priority.URGENT),
    ("Switch se spark aya", Priority.URGENT),
    ("Pankha kharab hai", Priority.HIGH),
    ("Wifi nahi chal raha", Priority.HIGH),
    ("Internet slow hai kabhi kabhi", Priority.LOW),
    ("Room ka bulb change karna hai", Priority.MEDIUM),
])
def test_classify_priority(text, priority):
    assert classify_priority(text) == priority


def test_complaint_auto_category_and_priority():
    complaint = make_complaint(title="Bijli nahi hai room mein")
    assert complaint.category == Category.ELECTRICITY
    assert complaint.priority == Priority.URGENT


def test_complaint_explicit_values_kept():
    complaint = make_complaint(category=Category.OTHER, priority=Priority.LOW)
    assert complaint.category == Category.OTHER
    assert complaint.priority == Priority.LOW


def test_complaint_title_required():
    with pytest.raises(ValueError):
        make_complaint(title="  ")


@pytest.mark.parametrize("priority,hours", [
    (Priority.URGENT, 4), (Priority.HIGH, 12),
    (Priority.MEDIUM, 48), (Priority.LOW, 120),
])
def test_sla_deadline(priority, hours):
    complaint = make_complaint(priority=priority)
    assert SLA_HOURS[priority] == hours
    assert complaint.deadline == CREATED + timedelta(hours=hours)


def test_overdue_detection():
    complaint = make_complaint(priority=Priority.URGENT)
    assert not complaint.is_overdue(CREATED + timedelta(hours=3))
    assert complaint.is_overdue(CREATED + timedelta(hours=5))
    complaint.transition(Status.RESOLVED, at=CREATED + timedelta(hours=6))
    assert not complaint.is_overdue(CREATED + timedelta(days=2))


def test_hours_remaining():
    complaint = make_complaint(priority=Priority.HIGH)
    assert complaint.hours_remaining(CREATED) == 12.0
    assert complaint.hours_remaining(CREATED + timedelta(hours=15)) == -3.0


def test_lifecycle_happy_path():
    complaint = make_complaint()
    complaint.transition(Status.IN_PROGRESS, at=CREATED + timedelta(hours=1))
    complaint.transition(Status.RESOLVED, at=CREATED + timedelta(hours=10))
    assert complaint.resolution_hours == 10.0
    assert complaint.met_sla is True
    complaint.transition(Status.CLOSED)
    assert complaint.status == Status.CLOSED


def test_lifecycle_illegal_jump_rejected():
    complaint = make_complaint()
    with pytest.raises(ValueError):
        complaint.transition(Status.CLOSED)
    complaint.transition(Status.RESOLVED, at=CREATED + timedelta(hours=1))
    complaint.transition(Status.CLOSED)
    with pytest.raises(ValueError):
        complaint.transition(Status.OPEN)


def test_reopen_clears_resolution():
    complaint = make_complaint()
    complaint.transition(Status.RESOLVED, at=CREATED + timedelta(hours=2))
    complaint.transition(Status.IN_PROGRESS, at=CREATED + timedelta(hours=3))
    assert complaint.resolved_at is None
    assert complaint.resolution_hours is None
    assert complaint.met_sla is None


def test_missed_sla_flag():
    complaint = make_complaint(priority=Priority.URGENT)
    complaint.transition(Status.RESOLVED, at=CREATED + timedelta(hours=9))
    assert complaint.met_sla is False


def test_overdue_and_open_lists():
    urgent = make_complaint(complaint_id="C1", priority=Priority.URGENT)
    low = make_complaint(complaint_id="C2", priority=Priority.LOW)
    done = make_complaint(complaint_id="C3", priority=Priority.URGENT)
    done.transition(Status.RESOLVED, at=CREATED + timedelta(hours=1))
    now = CREATED + timedelta(hours=30)
    assert [c.complaint_id for c in overdue_complaints([urgent, low, done], now)] == ["C1"]
    assert {c.complaint_id for c in open_complaints([urgent, low, done])} == {"C1", "C2"}


# -- mess -------------------------------------------------------------------

def test_default_menu_valid():
    assert validate_menu(default_menu()) == []


def test_validate_menu_reports_gaps():
    menu = default_menu()
    del menu["Friday"]
    menu["Monday"]["dinner"] = ""
    problems = validate_menu(menu)
    assert any("Friday" in p for p in problems)
    assert any("dinner" in p for p in problems)


def test_mess_members_filters_opt_out_and_checkout():
    students = [
        make_student("S1"),
        make_student("S2", "Bilal Ahmed", mess_opt_in=False),
        make_student("S3", "Usman Ali", check_in=date(2026, 9, 1),
                     check_out=date(2026, 12, 1)),
    ]
    assert [s.student_id for s in mess_members(students)] == ["S1"]


def test_split_mess_cost_equal():
    students = [make_student(f"S{i}", f"Student {i}") for i in range(1, 5)]
    shares = split_mess_cost(Decimal("36000"), students)
    assert shares == {f"S{i}": Decimal("9000") for i in range(1, 5)}


def test_split_mess_cost_rounding_sums_exact():
    students = [make_student(f"S{i}", f"Student {i}") for i in range(1, 4)]
    shares = split_mess_cost(Decimal("10000"), students)
    assert sum(shares.values()) == Decimal("10000")


def test_split_mess_cost_by_days_present():
    students = [make_student("S1"), make_student("S2", "Bilal Ahmed")]
    shares = split_mess_cost(Decimal("9000"), students,
                             days_present={"S1": 30, "S2": 15})
    assert shares["S1"] == Decimal("6000")
    assert shares["S2"] == Decimal("3000")


def test_split_mess_cost_no_members():
    assert split_mess_cost(Decimal("9000"), [make_student(mess_opt_in=False)]) == {}


def test_split_mess_cost_zero_days_rejected():
    with pytest.raises(ValueError):
        split_mess_cost(Decimal("9000"), [make_student()], days_present={"S1": 0})


# -- visitors ---------------------------------------------------------------

def make_visitor(**kwargs):
    defaults = dict(visitor_id="VIS-1", name="Guest", host_student_id="S1",
                    check_in=datetime(2026, 12, 15, 16, 0))
    defaults.update(kwargs)
    return Visitor(**defaults)


def test_visitor_duration_and_inside():
    visitor = make_visitor()
    assert visitor.is_inside
    assert visitor.duration_hours(datetime(2026, 12, 15, 18, 30)) == 2.5


def test_visitor_overstay_by_hours():
    visitor = make_visitor()
    assert not visitor.is_overstay(datetime(2026, 12, 15, 19, 0))
    assert visitor.is_overstay(datetime(2026, 12, 15, 20, 30))


def test_visitor_overstay_by_curfew():
    visitor = make_visitor(check_in=datetime(2026, 12, 15, 21, 0))
    assert visitor.is_overstay(datetime(2026, 12, 15, 22, 30), curfew=time(22, 0))


def test_checked_out_visitor_not_overstay():
    visitor = make_visitor(check_out=datetime(2026, 12, 15, 23, 0))
    assert not visitor.is_overstay(datetime(2026, 12, 16, 9, 0))


def test_visitor_validation():
    with pytest.raises(ValueError):
        make_visitor(name="")
    with pytest.raises(ValueError):
        make_visitor(check_out=datetime(2026, 12, 15, 15, 0))


def test_visitor_log_flow():
    log = VisitorLog()
    log.check_in(make_visitor())
    log.check_in(make_visitor(visitor_id="VIS-2", host_student_id="S2"))
    assert len(log.currently_inside()) == 2
    log.check_out("VIS-1", at=datetime(2026, 12, 15, 18, 0))
    assert [v.visitor_id for v in log.currently_inside()] == ["VIS-2"]
    assert len(log.visits_for("S1")) == 1
    with pytest.raises(ValueError):
        log.check_out("VIS-1")
    with pytest.raises(KeyError):
        log.check_out("VIS-99")
    with pytest.raises(ValueError):
        log.check_in(make_visitor(visitor_id="VIS-2"))


def test_visitor_log_overstays():
    log = VisitorLog()
    log.check_in(make_visitor())
    assert len(log.overstays(datetime(2026, 12, 15, 21, 0))) == 1
    assert log.overstays(datetime(2026, 12, 15, 18, 0)) == []


# -- leave ------------------------------------------------------------------

def make_leave(**kwargs):
    defaults = dict(request_id="LV-1", student_id="S1",
                    from_date=date(2026, 12, 20), to_date=date(2026, 12, 24),
                    reason="Ghar jana hai", destination="Bahawalpur")
    defaults.update(kwargs)
    return LeaveRequest(**defaults)


def test_leave_days_inclusive():
    assert make_leave().days == 5


def test_leave_invalid_dates():
    with pytest.raises(ValueError):
        make_leave(to_date=date(2026, 12, 19))


def test_leave_approve_reject_once():
    request = make_leave()
    request.approve("warden sahab")
    assert request.status == LeaveStatus.APPROVED
    assert request.decided_by == "warden sahab"
    with pytest.raises(ValueError):
        request.reject()
    other = make_leave(request_id="LV-2")
    other.reject()
    assert other.status == LeaveStatus.REJECTED


def test_leave_is_away_on():
    request = make_leave()
    assert not request.is_away_on(date(2026, 12, 22))  # still pending
    request.approve()
    assert request.is_away_on(date(2026, 12, 22))
    assert not request.is_away_on(date(2026, 12, 25))


def test_leave_book_overlap_protection():
    book = LeaveBook()
    book.add(make_leave())
    book.add(make_leave(request_id="LV-2", from_date=date(2026, 12, 23),
                        to_date=date(2026, 12, 27)))
    book.approve("LV-1")
    with pytest.raises(ValueError):
        book.approve("LV-2")
    assert book.pending()[0].request_id == "LV-2"
    assert book.away_on(date(2026, 12, 22)) == ["S1"]


def test_leave_book_duplicate_and_unknown():
    book = LeaveBook()
    book.add(make_leave())
    with pytest.raises(ValueError):
        book.add(make_leave())
    with pytest.raises(KeyError):
        book.approve("LV-99")
