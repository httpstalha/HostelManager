"""Streamlit dashboard for HostelManager (seeded synthetic sample data).

Run: ``streamlit run app.py`` — imports are guarded so tests and tooling
can import this file without Streamlit installed or running.
"""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent / "src"))

try:
    import streamlit as st
except ImportError:  # pragma: no cover - dashboard-only dependency
    st = None


def main() -> None:
    if st is None:
        raise SystemExit("streamlit is not installed; run: pip install -r requirements.txt")

    from datetime import datetime

    from hostelmanager import analytics
    from hostelmanager.billing import arrears_aging, balance, payment_reminder
    from hostelmanager.sample import build_demo_state

    state = build_demo_state()
    hostel = state.hostel
    summary = analytics.dashboard_summary(
        hostel, state.dues, state.payments, state.complaints, as_of=state.as_of,
        now=datetime.combine(state.as_of, datetime.max.time()),
    )

    st.set_page_config(page_title="HostelManager", layout="wide")
    st.title("🏠 HostelManager")
    st.caption(f"{hostel.name} — sample data, fully offline")

    col1, col2, col3, col4 = st.columns(4)
    col1.metric("Occupancy", f"{summary['occupied_beds']}/{summary['total_beds']}",
                f"{summary['occupancy_rate']:.0%}")
    col2.metric("Waitlist", summary["waitlisted"])
    col3.metric("Collected", f"Rs {summary['collected_revenue']:,}",
                f"{summary['collection_rate']:.0%} of expected")
    col4.metric("Outstanding", f"Rs {summary['outstanding']:,}")

    tab_rooms, tab_dues, tab_complaints, tab_mess, tab_reminder = st.tabs(
        ["Rooms", "Dues", "Complaints", "Mess Menu", "Reminder Preview"]
    )

    with tab_rooms:
        st.dataframe([
            {"Room": room.number, "Floor": room.floor, "Capacity": room.capacity,
             "Occupied": room.capacity - len(hostel.free_beds(room.number, state.as_of)),
             "Rent/bed": str(room.rent_per_bed), "AC": room.ac,
             "Attached bath": room.attached_bath}
            for room in sorted(hostel.rooms.values(), key=lambda r: r.number)
        ], use_container_width=True)

    with tab_dues:
        st.dataframe([
            {"Due": due.due_id, "Student": hostel.students[due.student_id].name,
             "Rent": str(due.rent), "Mess": str(due.mess),
             "Utilities": str(due.utilities), "Total": str(due.subtotal),
             "Balance": str(balance(due, state.payments, state.as_of))}
            for due in state.dues
        ], use_container_width=True)
        aging = arrears_aging(state.dues, state.payments, state.as_of)
        st.write("**Arrears aging:** " + " · ".join(f"{k}: Rs {v:,}" for k, v in aging.items()))

    with tab_complaints:
        now = datetime.combine(state.as_of, datetime.max.time())
        st.dataframe([
            {"ID": c.complaint_id, "Room": c.room_number, "Category": c.category.value,
             "Priority": c.priority.value, "Status": c.status.value,
             "Title": c.title, "Overdue": c.is_overdue(now)}
            for c in state.complaints
        ], use_container_width=True)

    with tab_mess:
        st.dataframe(
            [{"Day": day, **meals} for day, meals in state.menu.items()],
            use_container_width=True,
        )

    with tab_reminder:
        unpaid = [d for d in state.dues if balance(d, state.payments, state.as_of) > 0]
        if unpaid:
            labels = [f"{hostel.students[d.student_id].name} ({d.student_id})" for d in unpaid]
            choice = st.selectbox("Student", labels)
            due = unpaid[labels.index(choice)]
            student = hostel.students[due.student_id]
            st.code(payment_reminder(student, due, state.payments, state.as_of, hostel.name))
        else:
            st.success("Sab dues ada hain — koi reminder nahi chahiye.")


if __name__ == "__main__":
    main()
