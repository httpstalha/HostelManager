"""FastAPI app with an in-memory store seeded with synthetic sample data.

Run: ``uvicorn hostelmanager.api:app --reload`` (after ``pip install -e .``)
or ``PYTHONPATH=src uvicorn hostelmanager.api:app``.
"""

from __future__ import annotations

from datetime import datetime
from decimal import Decimal

from fastapi import FastAPI, HTTPException

from . import analytics
from .billing import amount_paid, balance, late_fee, payment_reminder, record_payment
from .complaints import Complaint
from .models import Allocation
from .sample import DemoState, build_demo_state
from .schemas import (
    AllocateIn,
    AllocateOut,
    ComplaintIn,
    ComplaintOut,
    DueOut,
    PaymentIn,
    PaymentOut,
    ReminderOut,
    RoomOut,
    StudentOut,
)

state: DemoState = build_demo_state()

app = FastAPI(
    title="HostelManager API",
    description="Offline-first hostel management: rooms, beds, dues, complaints, mess, visitors.",
    version="0.1.0",
)


def reset_state() -> DemoState:
    """Re-seed the in-memory store (used by tests)."""
    global state
    state = build_demo_state()
    return state


def _room_out(room) -> RoomOut:
    free = state.hostel.free_beds(room.number, state.as_of)
    return RoomOut(
        number=room.number, floor=room.floor, capacity=room.capacity,
        rent_per_bed=room.rent_per_bed, attached_bath=room.attached_bath,
        ac=room.ac, occupied=room.capacity - len(free), free_beds=free,
    )


def _due_out(due) -> DueOut:
    student = state.hostel.students[due.student_id]
    return DueOut(
        due_id=due.due_id, student_id=due.student_id, student_name=student.name,
        month=due.month, rent=due.rent, mess=due.mess, utilities=due.utilities,
        subtotal=due.subtotal, paid=amount_paid(due, state.payments),
        late_fee=late_fee(due, state.payments, state.as_of),
        balance=balance(due, state.payments, state.as_of), due_date=due.due_date,
    )


def _complaint_out(complaint: Complaint) -> ComplaintOut:
    return ComplaintOut(
        complaint_id=complaint.complaint_id, student_id=complaint.student_id,
        room_number=complaint.room_number, title=complaint.title,
        category=complaint.category.value, priority=complaint.priority.value,
        status=complaint.status.value, deadline=complaint.deadline.isoformat(),
        overdue=complaint.is_overdue(datetime.combine(state.as_of, datetime.max.time())),
    )


@app.get("/health")
def health() -> dict:
    return {"status": "ok", "hostel": state.hostel.name,
            "rooms": len(state.hostel.rooms), "students": len(state.hostel.students)}


@app.get("/rooms", response_model=list[RoomOut])
def list_rooms() -> list[RoomOut]:
    return [_room_out(room) for room in sorted(state.hostel.rooms.values(), key=lambda r: r.number)]


@app.get("/students", response_model=list[StudentOut])
def list_students() -> list[StudentOut]:
    waitlisted = {w.student_id for w in state.hostel.waitlist}
    result = []
    for student in state.hostel.students.values():
        alloc = state.hostel.allocation_for(student.student_id, state.as_of)
        result.append(StudentOut(
            student_id=student.student_id, name=student.name, phone=student.phone,
            university=student.university, mess_opt_in=student.mess_opt_in,
            room_number=alloc.room_number if alloc else None,
            bed_label=alloc.bed_label if alloc else None,
            waitlisted=student.student_id in waitlisted,
        ))
    return result


@app.get("/occupancy")
def occupancy() -> dict:
    hostel = state.hostel
    return {
        "total_beds": hostel.total_beds,
        "occupied_beds": hostel.occupied_beds(state.as_of),
        "free_beds": hostel.total_beds - hostel.occupied_beds(state.as_of),
        "occupancy_rate": analytics.occupancy_rate(hostel, state.as_of),
        "waitlisted": len(hostel.waitlist),
        "by_floor": analytics.occupancy_by_floor(hostel, state.as_of),
    }


@app.post("/allocate", response_model=AllocateOut)
def allocate(payload: AllocateIn) -> AllocateOut:
    if payload.student_id not in state.hostel.students:
        raise HTTPException(status_code=404, detail="unknown student")
    if payload.room_number and payload.room_number not in state.hostel.rooms:
        raise HTTPException(status_code=404, detail="unknown room")
    try:
        result = state.hostel.allocate(
            payload.student_id, room_number=payload.room_number, on=state.as_of,
            preferred_ac=payload.preferred_ac,
            preferred_attached_bath=payload.preferred_attached_bath,
        )
    except ValueError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    if isinstance(result, Allocation):
        return AllocateOut(student_id=payload.student_id, status="allocated",
                           room_number=result.room_number, bed_label=result.bed_label)
    position = [w.student_id for w in state.hostel.waitlist].index(payload.student_id) + 1
    return AllocateOut(student_id=payload.student_id, status="waitlisted",
                       waitlist_position=position)


@app.get("/dues", response_model=list[DueOut])
def list_dues(only_unpaid: bool = False) -> list[DueOut]:
    dues = [_due_out(due) for due in state.dues]
    return [d for d in dues if d.balance > 0] if only_unpaid else dues


@app.post("/payments", response_model=PaymentOut, status_code=201)
def create_payment(payload: PaymentIn) -> PaymentOut:
    due = next((d for d in state.dues if d.due_id == payload.due_id), None)
    if due is None:
        raise HTTPException(status_code=404, detail="unknown due")
    try:
        payment = record_payment(
            state.payments, due, Decimal(payload.amount),
            payload.paid_on or state.as_of, method=payload.method,
        )
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    return PaymentOut(
        payment_id=payment.payment_id, student_id=payment.student_id,
        due_id=payment.due_id, amount=payment.amount, paid_on=payment.paid_on,
        method=payment.method,
        remaining_balance=balance(due, state.payments, state.as_of),
    )


@app.get("/complaints", response_model=list[ComplaintOut])
def list_complaints() -> list[ComplaintOut]:
    return [_complaint_out(c) for c in state.complaints]


@app.post("/complaints", response_model=ComplaintOut, status_code=201)
def create_complaint(payload: ComplaintIn) -> ComplaintOut:
    if payload.student_id not in state.hostel.students:
        raise HTTPException(status_code=404, detail="unknown student")
    alloc = state.hostel.allocation_for(payload.student_id, state.as_of)
    complaint = Complaint(
        complaint_id=f"CMP-{len(state.complaints) + 1:03d}",
        student_id=payload.student_id,
        room_number=alloc.room_number if alloc else "-",
        title=payload.title,
        description=payload.description,
        created_at=datetime.combine(state.as_of, datetime.min.time()),
    )
    state.complaints.append(complaint)
    return _complaint_out(complaint)


@app.get("/analytics")
def get_analytics() -> dict:
    summary = analytics.dashboard_summary(
        state.hostel, state.dues, state.payments, state.complaints, as_of=state.as_of,
        now=datetime.combine(state.as_of, datetime.max.time()),
    )
    forecast = analytics.forecast_next_month_revenue(
        state.hostel, state.mess_fee, Decimal("1600"), on=state.as_of
    )
    return {
        **{key: (str(value) if isinstance(value, Decimal) else value)
           for key, value in summary.items()},
        "forecast_next_month": {
            key: (str(value) if isinstance(value, Decimal) else value)
            for key, value in forecast.items()
        },
    }


@app.get("/reminder-preview/{student_id}", response_model=ReminderOut)
def reminder_preview(student_id: str) -> ReminderOut:
    student = state.hostel.students.get(student_id)
    if student is None:
        raise HTTPException(status_code=404, detail="unknown student")
    due = next((d for d in state.dues if d.student_id == student_id), None)
    if due is None:
        raise HTTPException(status_code=404, detail="no dues for this student")
    return ReminderOut(
        student_id=student_id, student_name=student.name, phone=student.phone,
        message=payment_reminder(student, due, state.payments, state.as_of, state.hostel.name),
    )


@app.get("/mess/menu")
def mess_menu() -> dict:
    return state.menu


@app.get("/visitors/inside")
def visitors_inside() -> list[dict]:
    return [
        {"visitor_id": v.visitor_id, "name": v.name, "host_student_id": v.host_student_id,
         "check_in": v.check_in.isoformat(), "relation": v.relation}
        for v in state.visitors.currently_inside()
    ]
