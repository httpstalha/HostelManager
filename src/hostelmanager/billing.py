"""Monthly dues, payments, late fees, arrears and deposit refunds.

All money is :class:`decimal.Decimal`, quantised to whole rupees.
"""

from __future__ import annotations

import calendar
from dataclasses import dataclass, field
from datetime import date
from decimal import ROUND_HALF_UP, Decimal

from .models import ZERO, Hostel, Student

RUPEE = Decimal("1")
DEFAULT_LATE_FEE_PER_DAY = Decimal("100")
DEFAULT_LATE_FEE_CAP = Decimal("3000")


def money(value: Decimal | int | str) -> Decimal:
    """Quantise a value to whole rupees."""
    return Decimal(value).quantize(RUPEE, rounding=ROUND_HALF_UP)


def parse_month(month: str) -> tuple[int, int]:
    """Parse ``YYYY-MM`` into ``(year, month_number)``."""
    parts = month.strip().split("-")
    if len(parts) != 2:
        raise ValueError(f"invalid month {month!r}, expected YYYY-MM")
    year, month_number = int(parts[0]), int(parts[1])
    if not 1 <= month_number <= 12:
        raise ValueError(f"invalid month {month!r}")
    return year, month_number


@dataclass
class Due:
    """One student's bill for one month."""

    due_id: str
    student_id: str
    month: str  # YYYY-MM
    rent: Decimal
    mess: Decimal
    utilities: Decimal
    due_date: date

    def __post_init__(self) -> None:
        parse_month(self.month)
        for name in ("rent", "mess", "utilities"):
            value = Decimal(getattr(self, name))
            if value < ZERO:
                raise ValueError(f"{name} cannot be negative")
            setattr(self, name, money(value))

    @property
    def subtotal(self) -> Decimal:
        return self.rent + self.mess + self.utilities


@dataclass
class Payment:
    """A (possibly partial) payment against a due."""

    payment_id: str
    student_id: str
    due_id: str
    amount: Decimal
    paid_on: date
    method: str = "cash"  # cash | bank | easypaisa | jazzcash

    def __post_init__(self) -> None:
        self.amount = money(self.amount)
        if self.amount <= ZERO:
            raise ValueError("payment amount must be positive")


def payments_for(payments: list[Payment], due_id: str) -> list[Payment]:
    return [p for p in payments if p.due_id == due_id]


def amount_paid(due: Due, payments: list[Payment]) -> Decimal:
    return sum((p.amount for p in payments_for(payments, due.due_id)), ZERO)


def late_fee(due: Due, payments: list[Payment], as_of: date,
             per_day: Decimal = DEFAULT_LATE_FEE_PER_DAY,
             cap: Decimal = DEFAULT_LATE_FEE_CAP) -> Decimal:
    """Late fee for the still-unpaid part of a due, capped per month."""
    if amount_paid(due, payments) >= due.subtotal:
        return ZERO
    days_late = (as_of - due.due_date).days
    if days_late <= 0:
        return ZERO
    return min(Decimal(cap), Decimal(per_day) * days_late)


def balance(due: Due, payments: list[Payment], as_of: date,
            per_day: Decimal = DEFAULT_LATE_FEE_PER_DAY,
            cap: Decimal = DEFAULT_LATE_FEE_CAP) -> Decimal:
    """Outstanding amount including any late fee."""
    owed = due.subtotal + late_fee(due, payments, as_of, per_day, cap)
    return max(ZERO, owed - amount_paid(due, payments))


def is_paid(due: Due, payments: list[Payment], as_of: date) -> bool:
    return balance(due, payments, as_of) == ZERO


def record_payment(payments: list[Payment], due: Due, amount: Decimal,
                   paid_on: date, method: str = "cash",
                   payment_id: str | None = None) -> Payment:
    """Validate and append a payment; partial payments are welcome."""
    amount = money(amount)
    if amount <= ZERO:
        raise ValueError("payment amount must be positive")
    outstanding = balance(due, payments, paid_on)
    if amount > outstanding:
        raise ValueError(
            f"payment {amount} exceeds outstanding balance {outstanding} for {due.due_id}"
        )
    payment = Payment(
        payment_id=payment_id or f"PAY-{len(payments) + 1:04d}",
        student_id=due.student_id,
        due_id=due.due_id,
        amount=amount,
        paid_on=paid_on,
        method=method,
    )
    payments.append(payment)
    return payment


def generate_monthly_dues(hostel: Hostel, month: str, mess_fee: Decimal,
                          utilities_total: Decimal, due_day: int = 10) -> list[Due]:
    """Create one due per resident: bed rent + mess (if opted in) + utilities.

    The utilities bill for the whole hostel is split equally between the
    residents present in that month; the rounding remainder goes to the
    first resident so the split always adds up exactly.
    """
    year, month_number = parse_month(month)
    last_day = calendar.monthrange(year, month_number)[1]
    due_date = date(year, month_number, min(due_day, last_day))
    month_start = date(year, month_number, 1)
    month_end = date(year, month_number, last_day)

    residents = []
    for alloc in hostel.allocations:
        if alloc.start_date <= month_end and (alloc.end_date is None or alloc.end_date > month_start):
            residents.append((alloc, hostel.students[alloc.student_id]))
    if not residents:
        return []

    share = money(Decimal(utilities_total) / len(residents))
    remainder = money(utilities_total) - share * len(residents)

    dues: list[Due] = []
    for index, (alloc, student) in enumerate(sorted(residents, key=lambda r: r[1].student_id)):
        room = hostel.rooms[alloc.room_number]
        dues.append(Due(
            due_id=f"DUE-{month}-{student.student_id}",
            student_id=student.student_id,
            month=month,
            rent=room.rent_per_bed,
            mess=Decimal(mess_fee) if student.mess_opt_in else ZERO,
            utilities=share + (remainder if index == 0 else ZERO),
            due_date=due_date,
        ))
    return dues


def arrears_aging(dues: list[Due], payments: list[Payment], as_of: date) -> dict[str, Decimal]:
    """Outstanding subtotals bucketed by how overdue they are."""
    buckets = {"current": ZERO, "1-30": ZERO, "31-60": ZERO, "61-90": ZERO, "90+": ZERO}
    for due in dues:
        unpaid = due.subtotal - amount_paid(due, payments)
        if unpaid <= ZERO:
            continue
        days = (as_of - due.due_date).days
        if days <= 0:
            key = "current"
        elif days <= 30:
            key = "1-30"
        elif days <= 60:
            key = "31-60"
        elif days <= 90:
            key = "61-90"
        else:
            key = "90+"
        buckets[key] += unpaid
    return buckets


def student_outstanding(student_id: str, dues: list[Due], payments: list[Payment],
                        as_of: date) -> Decimal:
    """Total balance (with late fees) a student owes across all dues."""
    return sum(
        (balance(d, payments, as_of) for d in dues if d.student_id == student_id), ZERO
    )


@dataclass
class Refund:
    """Security-deposit settlement at checkout."""

    deposit: Decimal
    deductions: dict[str, Decimal] = field(default_factory=dict)
    unpaid_dues: Decimal = ZERO

    @property
    def total_deductions(self) -> Decimal:
        return sum(self.deductions.values(), ZERO) + self.unpaid_dues

    @property
    def refund_amount(self) -> Decimal:
        return max(ZERO, self.deposit - self.total_deductions)

    @property
    def amount_owed(self) -> Decimal:
        """Extra the student still owes when deductions exceed the deposit."""
        return max(ZERO, self.total_deductions - self.deposit)


def deposit_refund(student: Student, deductions: dict[str, Decimal] | None = None,
                   unpaid_dues: Decimal = ZERO) -> Refund:
    """Calculate the deposit refund after damage/cleaning deductions."""
    clean = {}
    for label, value in (deductions or {}).items():
        value = money(value)
        if value < ZERO:
            raise ValueError(f"deduction {label!r} cannot be negative")
        clean[label] = value
    if unpaid_dues < ZERO:
        raise ValueError("unpaid_dues cannot be negative")
    return Refund(deposit=money(student.security_deposit), deductions=clean,
                  unpaid_dues=money(unpaid_dues))


def payment_reminder(student: Student, due: Due, payments: list[Payment],
                     as_of: date, hostel_name: str = "Hostel") -> str:
    """Roman Urdu WhatsApp-ready reminder (or a thank-you when paid)."""
    outstanding = balance(due, payments, as_of)
    if outstanding == ZERO:
        return (
            f"Assalamualaikum {student.name}, {hostel_name} ki taraf se shukriya! "
            f"Aap ke {due.month} ke dues mukammal ada ho chuke hain."
        )
    fee = late_fee(due, payments, as_of)
    paid = amount_paid(due, payments)
    lines = [
        f"Assalamualaikum {student.name}, {hostel_name} ki taraf se yaad dehani hai.",
        f"Aap ke {due.month} ke dues ka baqaya Rs {outstanding:,} hai "
        f"(kul Rs {due.subtotal:,}"
        + (f", ada shuda Rs {paid:,}" if paid else "")
        + (f", late fee Rs {fee:,}" if fee else "")
        + ").",
        f"Baraye meharbani {due.due_date.isoformat()} tak adaigi kar dein. Shukriya!",
    ]
    return "\n".join(lines)
