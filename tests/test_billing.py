"""Dues generation, payments, late fees, arrears, refunds, reminders."""

from datetime import date
from decimal import Decimal

import pytest

from conftest import START, make_student
from hostelmanager.billing import (
    Due,
    Payment,
    amount_paid,
    arrears_aging,
    balance,
    deposit_refund,
    generate_monthly_dues,
    is_paid,
    late_fee,
    money,
    parse_month,
    payment_reminder,
    record_payment,
    student_outstanding,
)


def make_due(**kwargs):
    defaults = dict(due_id="DUE-2026-12-S1", student_id="S1", month="2026-12",
                    rent=Decimal("10000"), mess=Decimal("9000"),
                    utilities=Decimal("1600"), due_date=date(2026, 12, 10))
    defaults.update(kwargs)
    return Due(**defaults)


def test_money_quantises_to_rupees():
    assert money(Decimal("100.4")) == Decimal("100")
    assert money(Decimal("100.5")) == Decimal("101")


@pytest.mark.parametrize("bad", ["2026-13", "2026/12", "Dec-2026", "2026"])
def test_parse_month_rejects_bad(bad):
    with pytest.raises(ValueError):
        parse_month(bad)


def test_due_subtotal():
    assert make_due().subtotal == Decimal("20600")


def test_due_negative_component_rejected():
    with pytest.raises(ValueError):
        make_due(rent=Decimal("-1"))


def test_payment_must_be_positive():
    with pytest.raises(ValueError):
        Payment("P1", "S1", "D1", Decimal("0"), START)


def test_generate_dues_one_per_resident(filled_hostel):
    dues = generate_monthly_dues(filled_hostel, "2026-12", Decimal("9000"), Decimal("8000"))
    assert len(dues) == 5
    assert all(d.due_date == date(2026, 12, 10) for d in dues)


def test_generate_dues_rent_from_room(filled_hostel):
    dues = generate_monthly_dues(filled_hostel, "2026-12", Decimal("9000"), Decimal("8000"))
    by_student = {d.student_id: d for d in dues}
    alloc = filled_hostel.allocation_for("S1", START)
    assert by_student["S1"].rent == filled_hostel.rooms[alloc.room_number].rent_per_bed


def test_generate_dues_utilities_split_exact(filled_hostel):
    dues = generate_monthly_dues(filled_hostel, "2026-12", Decimal("9000"), Decimal("8001"))
    assert sum(d.utilities for d in dues) == Decimal("8001")


def test_generate_dues_mess_opt_out(hostel):
    hostel.add_student(make_student("S1", mess_opt_in=False))
    hostel.allocate("S1", on=START)
    dues = generate_monthly_dues(hostel, "2026-12", Decimal("9000"), Decimal("1000"))
    assert dues[0].mess == Decimal("0")
    assert dues[0].utilities == Decimal("1000")


def test_generate_dues_empty_hostel(hostel):
    assert generate_monthly_dues(hostel, "2026-12", Decimal("9000"), Decimal("1000")) == []


def test_generate_dues_due_day_clamped(hostel):
    hostel.add_student(make_student())
    hostel.allocate("S1", on=date(2026, 2, 1))
    dues = generate_monthly_dues(hostel, "2026-02", Decimal("9000"), Decimal("0"), due_day=31)
    assert dues[0].due_date == date(2026, 2, 28)


def test_partial_payment_and_balance():
    due, payments = make_due(), []
    record_payment(payments, due, Decimal("10000"), date(2026, 12, 5))
    assert amount_paid(due, payments) == Decimal("10000")
    assert balance(due, payments, date(2026, 12, 10)) == Decimal("10600")
    assert not is_paid(due, payments, date(2026, 12, 10))


def test_full_payment_marks_paid():
    due, payments = make_due(), []
    record_payment(payments, due, due.subtotal, date(2026, 12, 5), method="easypaisa")
    assert is_paid(due, payments, date(2026, 12, 20))
    assert balance(due, payments, date(2026, 12, 20)) == Decimal("0")


def test_overpayment_rejected():
    due, payments = make_due(), []
    with pytest.raises(ValueError):
        record_payment(payments, due, due.subtotal + 1, date(2026, 12, 5))


def test_zero_payment_rejected():
    due, payments = make_due(), []
    with pytest.raises(ValueError):
        record_payment(payments, due, Decimal("0"), date(2026, 12, 5))


def test_payment_ids_generated():
    due, payments = make_due(), []
    first = record_payment(payments, due, Decimal("100"), date(2026, 12, 5))
    second = record_payment(payments, due, Decimal("100"), date(2026, 12, 6))
    assert first.payment_id != second.payment_id


@pytest.mark.parametrize("as_of,expected", [
    (date(2026, 12, 9), "0"),
    (date(2026, 12, 10), "0"),
    (date(2026, 12, 11), "100"),
    (date(2026, 12, 20), "1000"),
    (date(2027, 6, 1), "3000"),  # cap
])
def test_late_fee_schedule(as_of, expected):
    assert late_fee(make_due(), [], as_of) == Decimal(expected)


def test_late_fee_custom_rate_and_cap():
    fee = late_fee(make_due(), [], date(2026, 12, 20),
                   per_day=Decimal("50"), cap=Decimal("400"))
    assert fee == Decimal("400")


def test_late_fee_waived_when_paid_in_full():
    due, payments = make_due(), []
    record_payment(payments, due, due.subtotal, date(2026, 12, 5))
    assert late_fee(due, payments, date(2027, 1, 1)) == Decimal("0")


def test_balance_includes_late_fee():
    due = make_due()
    assert balance(due, [], date(2026, 12, 15)) == due.subtotal + Decimal("500")


def test_arrears_aging_buckets():
    dues = [
        make_due(due_id="D1", due_date=date(2026, 12, 20)),
        make_due(due_id="D2", due_date=date(2026, 12, 1)),
        make_due(due_id="D3", due_date=date(2026, 10, 15)),
        make_due(due_id="D4", due_date=date(2026, 8, 1)),
    ]
    aging = arrears_aging(dues, [], date(2026, 12, 15))
    assert aging["current"] == dues[0].subtotal
    assert aging["1-30"] == dues[1].subtotal
    assert aging["61-90"] == dues[2].subtotal
    assert aging["90+"] == dues[3].subtotal


def test_arrears_aging_ignores_paid():
    due, payments = make_due(), []
    record_payment(payments, due, due.subtotal, date(2026, 12, 5))
    aging = arrears_aging([due], payments, date(2027, 2, 1))
    assert all(value == 0 for value in aging.values())


def test_student_outstanding_across_months():
    dues = [make_due(), make_due(due_id="DUE-2027-01-S1", month="2027-01",
                                 due_date=date(2027, 1, 10))]
    total = student_outstanding("S1", dues, [], date(2026, 12, 10))
    assert total == dues[0].subtotal + dues[1].subtotal
    assert student_outstanding("S99", dues, [], date(2026, 12, 10)) == Decimal("0")


def test_deposit_refund_basic():
    student = make_student(security_deposit=Decimal("15000"))
    refund = deposit_refund(student, {"paint": Decimal("2000"), "cleaning": Decimal("500")})
    assert refund.refund_amount == Decimal("12500")
    assert refund.amount_owed == Decimal("0")


def test_deposit_refund_with_unpaid_dues():
    student = make_student(security_deposit=Decimal("15000"))
    refund = deposit_refund(student, {}, unpaid_dues=Decimal("20600"))
    assert refund.refund_amount == Decimal("0")
    assert refund.amount_owed == Decimal("5600")


def test_deposit_refund_negative_deduction_rejected():
    student = make_student(security_deposit=Decimal("15000"))
    with pytest.raises(ValueError):
        deposit_refund(student, {"paint": Decimal("-100")})


def test_reminder_unpaid_roman_urdu():
    student, due = make_student(name="Ali Khan"), make_due()
    message = payment_reminder(student, due, [], date(2026, 12, 15), "Al-Noor Hostel")
    assert "Assalamualaikum Ali Khan" in message
    assert "baqaya" in message
    assert "21,100" in message  # subtotal + 5 days late fee
    assert "late fee" in message


def test_reminder_partial_payment_mentions_paid():
    student, due, payments = make_student(), make_due(), []
    record_payment(payments, due, Decimal("10000"), date(2026, 12, 5))
    message = payment_reminder(student, due, payments, date(2026, 12, 10), "Hostel")
    assert "ada shuda Rs 10,000" in message


def test_reminder_paid_thanks_student():
    student, due, payments = make_student(), make_due(), []
    record_payment(payments, due, due.subtotal, date(2026, 12, 5))
    message = payment_reminder(student, due, payments, date(2026, 12, 15), "Hostel")
    assert "shukriya" in message
    assert "mukammal ada" in message
