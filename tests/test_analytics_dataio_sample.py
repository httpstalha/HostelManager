"""Analytics, CSV import/export and the synthetic sample generator."""

from datetime import date, datetime, timedelta
from decimal import Decimal
from pathlib import Path

import pytest

from conftest import START, make_student
from hostelmanager import analytics
from hostelmanager.billing import generate_monthly_dues, record_payment
from hostelmanager.complaints import Category, Complaint, Status
from hostelmanager.dataio import (
    export_payments_csv,
    export_rooms_csv,
    export_students_csv,
    import_payments_csv,
    import_rooms_csv,
    import_students_csv,
)
from hostelmanager.models import Hostel, Room
from hostelmanager.sample import build_demo_state, generate_sample_hostel, generate_students

DATA_DIR = Path(__file__).resolve().parents[1] / "data"


def test_occupancy_rate_empty_and_partial(filled_hostel):
    assert analytics.occupancy_rate(Hostel()) == 0.0
    assert analytics.occupancy_rate(filled_hostel, START) == round(5 / 9, 4)


def test_occupancy_by_floor(filled_hostel):
    by_floor = analytics.occupancy_by_floor(filled_hostel, START)
    assert by_floor[0]["beds"] == 5
    assert by_floor[1]["beds"] == 4
    assert by_floor[0]["occupied"] + by_floor[1]["occupied"] == 5


def test_revenue_summary(filled_hostel):
    dues = generate_monthly_dues(filled_hostel, "2026-12", Decimal("9000"), Decimal("5000"))
    payments = []
    record_payment(payments, dues[0], dues[0].subtotal, date(2026, 12, 5))
    summary = analytics.revenue_summary(dues, payments, as_of=date(2026, 12, 10))
    assert summary["expected"] == sum(d.subtotal for d in dues)
    assert summary["collected"] == dues[0].subtotal
    assert summary["fully_paid"] == 1
    assert 0 < summary["collection_rate"] < 1
    assert summary["outstanding"] == summary["expected"] - summary["collected"]


def test_revenue_summary_no_dues():
    summary = analytics.revenue_summary([], [], as_of=START)
    assert summary["collection_rate"] == 0.0
    assert summary["expected"] == Decimal("0")


def test_monthly_trend_sorted(filled_hostel):
    dues = (generate_monthly_dues(filled_hostel, "2027-01", Decimal("9000"), Decimal("0"))
            + generate_monthly_dues(filled_hostel, "2026-12", Decimal("9000"), Decimal("0")))
    trend = analytics.monthly_trend(dues, [])
    assert [row["month"] for row in trend] == ["2026-12", "2027-01"]
    assert all(row["collected"] == 0 for row in trend)


def _complaint(cid, title, resolved_hours=None):
    complaint = Complaint(cid, "S1", "101", title, created_at=datetime(2026, 12, 12, 9, 0))
    if resolved_hours is not None:
        complaint.transition(Status.RESOLVED,
                             at=complaint.created_at + timedelta(hours=resolved_hours))
    return complaint


def test_top_complaint_categories():
    complaints = [_complaint("C1", "pani nahi"), _complaint("C2", "tap leak hai"),
                  _complaint("C3", "wifi slow")]
    top = analytics.top_complaint_categories(complaints)
    assert top[0] == (Category.WATER.value, 2)


def test_average_resolution_and_sla_rate():
    complaints = [_complaint("C1", "wifi slow", resolved_hours=10),
                  _complaint("C2", "pani nahi", resolved_hours=20),
                  _complaint("C3", "mess khana")]
    assert analytics.average_resolution_hours(complaints) == 15.0
    # wifi/low SLA is 120h (met), water/urgent SLA is 4h (missed)
    assert analytics.sla_compliance_rate(complaints) == 0.5


def test_analytics_none_when_nothing_resolved():
    complaints = [_complaint("C1", "wifi slow")]
    assert analytics.average_resolution_hours(complaints) is None
    assert analytics.sla_compliance_rate(complaints) is None


def test_forecast_next_month(filled_hostel):
    forecast = analytics.forecast_next_month_revenue(
        filled_hostel, Decimal("9000"), Decimal("1000"), on=START)
    assert forecast["residents"] == 5
    assert forecast["mess"] == Decimal("45000")  # all opted in
    assert forecast["utilities"] == Decimal("5000")
    assert forecast["total"] == forecast["rent"] + forecast["mess"] + forecast["utilities"]
    assert forecast["waitlisted"] == 0


def test_dashboard_summary_demo(demo):
    summary = analytics.dashboard_summary(
        demo.hostel, demo.dues, demo.payments, demo.complaints,
        as_of=demo.as_of, now=datetime(2026, 12, 15, 23, 59))
    assert summary["occupied_beds"] + summary["free_beds"] == summary["total_beds"]
    assert summary["waitlisted"] == len(demo.hostel.waitlist)
    assert summary["open_complaints"] + 2 == len(demo.complaints)  # two resolved in seed


# -- CSV --------------------------------------------------------------------

ROOMS_CSV = ("number,floor,capacity,rent_per_bed,attached_bath,ac\n"
             "101,0,3,10000,yes,no\n102,0,2,14000,yes,yes\n")


def test_import_rooms_ok():
    rooms, errors = import_rooms_csv(ROOMS_CSV)
    assert errors == []
    assert len(rooms) == 2
    assert rooms[1].ac and rooms[0].attached_bath


def test_import_rooms_collects_errors():
    bad = ROOMS_CSV + "103,x,3,10000,yes,no\n101,1,2,9000,no,no\n104,1,0,9000,no,maybe\n"
    rooms, errors = import_rooms_csv(bad)
    assert len(rooms) == 2
    assert len(errors) == 3
    assert errors[0].startswith("row 4")


def test_rooms_csv_roundtrip():
    rooms, _ = import_rooms_csv(ROOMS_CSV)
    again, errors = import_rooms_csv(export_rooms_csv(rooms))
    assert errors == []
    assert [(r.number, r.capacity, r.rent_per_bed) for r in again] == \
           [(r.number, r.capacity, r.rent_per_bed) for r in rooms]


STUDENTS_CSV = (
    "student_id,name,phone,university,check_in,mess_opt_in,security_deposit,"
    "sleep_time,study_hours,smoking,cleanliness\n"
    "STU-001,Ali Khan,0300-1234567,Islamia University of Bahawalpur,2026-09-01,yes,15000,23:00,5,no,4\n"
    "STU-002,,0300-7654321,,2026-09-01,yes,15000,23:00,5,no,4\n"
)


def test_import_students_ok_and_errors():
    students, errors = import_students_csv(STUDENTS_CSV)
    assert len(students) == 1
    assert len(errors) == 1
    assert students[0].preferences.cleanliness == 4
    assert students[0].security_deposit == Decimal("15000")


def test_students_csv_roundtrip():
    students = [make_student("S1", university="UET Lahore", security_deposit=Decimal("15000"))]
    again, errors = import_students_csv(export_students_csv(students))
    assert errors == []
    assert again[0].name == "Ali Khan"
    assert again[0].university == "UET Lahore"


PAYMENTS_CSV = ("payment_id,student_id,due_id,amount,paid_on,method\n"
                "PAY-1,S1,DUE-2026-12-S1,10000,2026-12-05,easypaisa\n"
                "PAY-2,S1,DUE-2026-12-S1,-500,2026-12-06,cash\n")


def test_import_payments_ok_and_errors():
    payments, errors = import_payments_csv(PAYMENTS_CSV)
    assert len(payments) == 1
    assert len(errors) == 1
    assert payments[0].method == "easypaisa"


def test_payments_csv_roundtrip():
    payments, _ = import_payments_csv(PAYMENTS_CSV)
    again, errors = import_payments_csv(export_payments_csv(payments))
    assert errors == []
    assert again[0].amount == Decimal("10000")


@pytest.mark.parametrize("filename,importer", [
    ("sample_rooms.csv", import_rooms_csv),
    ("sample_students.csv", import_students_csv),
    ("sample_payments.csv", import_payments_csv),
])
def test_bundled_sample_csvs_parse(filename, importer):
    records, errors = importer((DATA_DIR / filename).read_text(encoding="utf-8"))
    assert errors == []
    assert len(records) >= 10


def test_import_empty_csv():
    assert import_rooms_csv("") == ([], [])


# -- sample generator ---------------------------------------------------------

def test_sample_hostel_deterministic():
    first = generate_sample_hostel(seed=7)
    second = generate_sample_hostel(seed=7)
    assert [s.name for s in first.students.values()] == \
           [s.name for s in second.students.values()]
    assert first.occupied_beds(date(2026, 12, 15)) == second.occupied_beds(date(2026, 12, 15))


def test_sample_hostel_never_overfills():
    hostel = generate_sample_hostel()
    assert hostel.occupied_beds(date(2026, 12, 15)) <= hostel.total_beds
    assert len(hostel.waitlist) == len(hostel.students) - hostel.total_beds


def test_sample_students_synthetic_phones():
    for student in generate_students(20, seed=3):
        assert student.phone.startswith("03")
        assert student.cnic == ""  # no fake CNICs generated


def test_demo_state_coherent(demo):
    assert len(demo.dues) == demo.hostel.occupied_beds(demo.as_of)
    assert demo.complaints and demo.visitors.currently_inside()
    assert demo.leaves.pending()
    assert set(demo.menu) == {"Monday", "Tuesday", "Wednesday", "Thursday",
                              "Friday", "Saturday", "Sunday"}


def test_demo_state_deterministic():
    first, second = build_demo_state(), build_demo_state()
    assert [d.subtotal for d in first.dues] == [d.subtotal for d in second.dues]
    assert len(first.payments) == len(second.payments)
