"""FastAPI endpoints (in-memory seeded store) and the offline CLI."""

from decimal import Decimal

import pytest
from fastapi.testclient import TestClient

from conftest import make_student
from hostelmanager import api
from hostelmanager.cli import main as cli_main


@pytest.fixture
def client():
    api.reset_state()
    return TestClient(api.app)


def test_health(client):
    response = client.get("/health")
    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "ok"
    assert body["rooms"] == 12


def test_list_rooms(client):
    rooms = client.get("/rooms").json()
    assert len(rooms) == 12
    assert all(room["occupied"] <= room["capacity"] for room in rooms)
    assert all(len(room["free_beds"]) == room["capacity"] - room["occupied"]
               for room in rooms)


def test_list_students_with_waitlist_flags(client):
    students = client.get("/students").json()
    assert len(students) == 36
    assert sum(1 for s in students if s["waitlisted"]) == 3
    assert sum(1 for s in students if s["bed_label"]) == 33


def test_occupancy_endpoint(client):
    body = client.get("/occupancy").json()
    assert body["occupied_beds"] + body["free_beds"] == body["total_beds"]
    assert 0 <= body["occupancy_rate"] <= 1
    assert body["by_floor"]


def test_allocate_unknown_student_404(client):
    response = client.post("/allocate", json={"student_id": "STU-999"})
    assert response.status_code == 404


def test_allocate_unknown_room_404(client):
    response = client.post("/allocate",
                           json={"student_id": "STU-001", "room_number": "999"})
    assert response.status_code == 404


def test_allocate_already_housed_409(client):
    housed = next(s for s in client.get("/students").json() if s["bed_label"])
    response = client.post("/allocate", json={"student_id": housed["student_id"]})
    assert response.status_code == 409


def test_allocate_new_student_waitlisted_when_full(client):
    api.state.hostel.add_student(make_student("STU-NEW", "New Student"))
    response = client.post("/allocate", json={"student_id": "STU-NEW"})
    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "waitlisted"
    assert body["waitlist_position"] == 4


def test_allocate_new_student_gets_freed_bed(client):
    # Clear the waitlist, free one bed, then a new student can take it.
    api.state.hostel.waitlist.clear()
    resident = api.state.hostel.active_allocations(api.state.as_of)[0]
    api.state.hostel.checkout(resident.student_id, api.state.as_of)
    api.state.hostel.add_student(make_student("STU-NEW", "New Student"))
    response = client.post("/allocate", json={"student_id": "STU-NEW"})
    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "allocated"
    assert body["room_number"] and body["bed_label"]


def test_list_dues_and_unpaid_filter(client):
    dues = client.get("/dues").json()
    unpaid = client.get("/dues", params={"only_unpaid": True}).json()
    assert len(dues) == 33
    assert 0 < len(unpaid) < len(dues)
    assert all(Decimal(str(d["balance"])) > 0 for d in unpaid)
    sample = dues[0]
    assert Decimal(str(sample["subtotal"])) == (
        Decimal(str(sample["rent"])) + Decimal(str(sample["mess"]))
        + Decimal(str(sample["utilities"]))
    )


def test_create_payment_partial(client):
    unpaid = client.get("/dues", params={"only_unpaid": True}).json()[0]
    response = client.post("/payments", json={
        "due_id": unpaid["due_id"], "amount": "1000", "method": "jazzcash",
    })
    assert response.status_code == 201
    body = response.json()
    assert Decimal(str(body["remaining_balance"])) == \
        Decimal(str(unpaid["balance"])) - Decimal("1000")


def test_create_payment_unknown_due_404(client):
    response = client.post("/payments", json={"due_id": "DUE-X", "amount": "100"})
    assert response.status_code == 404


def test_create_payment_overpay_422(client):
    due = client.get("/dues").json()[0]
    response = client.post("/payments", json={
        "due_id": due["due_id"], "amount": "999999",
    })
    assert response.status_code == 422


def test_create_payment_nonpositive_422(client):
    due = client.get("/dues").json()[0]
    response = client.post("/payments", json={"due_id": due["due_id"], "amount": "0"})
    assert response.status_code == 422


def test_list_and_create_complaint(client):
    complaints = client.get("/complaints").json()
    assert len(complaints) == 6
    housed = next(s for s in client.get("/students").json() if s["bed_label"])
    response = client.post("/complaints", json={
        "student_id": housed["student_id"],
        "title": "Room mein pani nahi aa raha",
        "description": "Motor check karein",
    })
    assert response.status_code == 201
    body = response.json()
    assert body["category"] == "water"
    assert body["priority"] == "urgent"
    assert body["status"] == "open"
    assert len(client.get("/complaints").json()) == 7


def test_create_complaint_unknown_student_404(client):
    response = client.post("/complaints",
                           json={"student_id": "STU-999", "title": "wifi slow"})
    assert response.status_code == 404


def test_analytics_endpoint(client):
    body = client.get("/analytics").json()
    assert body["total_beds"] == 33
    assert 0 <= body["collection_rate"] <= 1
    assert Decimal(body["forecast_next_month"]["total"]) > 0
    assert body["top_complaint_categories"]


def test_reminder_preview(client):
    unpaid = client.get("/dues", params={"only_unpaid": True}).json()[0]
    response = client.get(f"/reminder-preview/{unpaid['student_id']}")
    assert response.status_code == 200
    body = response.json()
    assert "Assalamualaikum" in body["message"]
    assert "baqaya" in body["message"]
    assert body["phone"]


def test_reminder_preview_unknown_404(client):
    assert client.get("/reminder-preview/STU-999").status_code == 404


def test_mess_menu_and_visitors(client):
    menu = client.get("/mess/menu").json()
    assert "Friday" in menu and "biryani" in menu["Friday"]["lunch"].lower()
    inside = client.get("/visitors/inside").json()
    assert len(inside) == 1


# -- CLI --------------------------------------------------------------------

@pytest.mark.parametrize("argv,expected", [
    (["occupancy"], "occupied"),
    (["dues"], "Arrears aging"),
    (["dues", "--unpaid"], "dues shown"),
    (["complaints"], "Overdue:"),
    (["allocate-demo"], "Waitlist"),
])
def test_cli_commands(argv, expected, capsys):
    assert cli_main(argv) == 0
    assert expected in capsys.readouterr().out


def test_cli_reminder(capsys):
    assert cli_main(["reminder", "STU-001"]) == 0
    assert "Assalamualaikum" in capsys.readouterr().out


def test_cli_reminder_unknown_student(capsys):
    assert cli_main(["reminder", "STU-999"]) == 1
    assert "Unknown student" in capsys.readouterr().err


def test_app_module_imports_without_streamlit_running():
    import importlib.util
    from pathlib import Path

    spec = importlib.util.spec_from_file_location(
        "hostelmanager_app", Path(__file__).resolve().parents[1] / "app.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)  # must not launch a server or crash
    assert callable(module.main)
