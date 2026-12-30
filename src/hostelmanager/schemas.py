"""Pydantic request/response schemas for the FastAPI layer."""

from __future__ import annotations

from datetime import date
from decimal import Decimal

from pydantic import BaseModel, Field


class RoomOut(BaseModel):
    number: str
    floor: int
    capacity: int
    rent_per_bed: Decimal
    attached_bath: bool
    ac: bool
    occupied: int
    free_beds: list[str]


class StudentOut(BaseModel):
    student_id: str
    name: str
    phone: str
    university: str
    mess_opt_in: bool
    room_number: str | None = None
    bed_label: str | None = None
    waitlisted: bool = False


class AllocateIn(BaseModel):
    student_id: str
    room_number: str | None = None
    preferred_ac: bool = False
    preferred_attached_bath: bool = False


class AllocateOut(BaseModel):
    student_id: str
    status: str  # allocated | waitlisted
    room_number: str | None = None
    bed_label: str | None = None
    waitlist_position: int | None = None


class DueOut(BaseModel):
    due_id: str
    student_id: str
    student_name: str
    month: str
    rent: Decimal
    mess: Decimal
    utilities: Decimal
    subtotal: Decimal
    paid: Decimal
    late_fee: Decimal
    balance: Decimal
    due_date: date


class PaymentIn(BaseModel):
    due_id: str
    amount: Decimal = Field(gt=0)
    method: str = "cash"
    paid_on: date | None = None


class PaymentOut(BaseModel):
    payment_id: str
    student_id: str
    due_id: str
    amount: Decimal
    paid_on: date
    method: str
    remaining_balance: Decimal


class ComplaintIn(BaseModel):
    student_id: str
    title: str
    description: str = ""


class ComplaintOut(BaseModel):
    complaint_id: str
    student_id: str
    room_number: str
    title: str
    category: str
    priority: str
    status: str
    deadline: str
    overdue: bool


class ReminderOut(BaseModel):
    student_id: str
    student_name: str
    phone: str
    message: str
