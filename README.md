# HostelManager

[![CI](https://github.com/httpstalha/HostelManager/actions/workflows/ci.yml/badge.svg)](https://github.com/httpstalha/HostelManager/actions/workflows/ci.yml)
![Python](https://img.shields.io/badge/python-3.12-blue)
![License](https://img.shields.io/badge/license-MIT-green)

**Offline-first hostel management for student hostels in Pakistan** — rooms and beds, monthly dues, complaints, mess, visitors and leave requests, without the register-and-WhatsApp chaos.

Most student hostels still run on paper registers: who got which bed, who paid this month, whose complaint is pending, who is inside the gate. HostelManager replaces that with one small, dependable system that works fully offline on a single laptop — a pure-Python core, a FastAPI backend, a Streamlit dashboard and a CLI, all seeded with synthetic sample data so it runs the moment you clone it.

## Features

- **Rooms & beds** — capacity is enforced hard: a full hostel waitlists new students instead of overfilling rooms, and a checkout automatically promotes the waitlist (FIFO, honouring AC / attached-bath preferences).
- **Roommate compatibility** — sleep schedule, study hours, smoking and cleanliness are scored 0–100 to suggest the best room for a new resident instead of random allotment.
- **Monthly dues** — one bill per resident (bed rent + mess + an equal utilities split that always adds up to the paisa), partial payments, per-day late fee with a cap, arrears aging buckets (current / 1–30 / 31–60 / 61–90 / 90+), and security-deposit refund calculation with deductions at checkout.
- **Roman Urdu reminders** — WhatsApp-ready payment reminders generated from the actual balance, e.g. *"Assalamualaikum Ali Khan, … aap ke dues ka baqaya Rs 21,100 hai …"*, and a thank-you message when dues are cleared.
- **Complaints with SLA** — categories (water, electricity, wifi, cleaning, mess, other) and priority are inferred from English + Roman Urdu keywords (*"pani nahi aa raha"* → water, urgent), each priority has an SLA deadline (4h–120h), overdue complaints surface automatically, and the lifecycle (open → in progress → resolved → closed, with reopen) is validated.
- **Mess** — weekly menu, per-student opt-in/opt-out, and monthly mess cost splitting (equal share or proportional to days present).
- **Gate register** — visitor check-in/out with overstay flags (max-stay hours + night curfew) and leave / gate-pass requests with warden approval and overlap protection.
- **Analytics** — occupancy rate overall and per floor, expected vs collected revenue, collection rate, top complaint categories, average resolution time, SLA compliance, and next-month revenue forecast from current occupancy.
- **CSV import/export** — rooms, students and payments with row-level validation errors collected instead of crashing, so a warden can fix the sheet and re-import.
- **Three interfaces** — FastAPI REST API, Streamlit dashboard, and an offline CLI (`occupancy`, `dues`, `reminder`, `complaints`, `allocate-demo`).

All money is `Decimal` (whole rupees), the core logic is pure standard library, and the bundled sample data is clearly synthetic — fake names, fake 03xx numbers, no real CNICs.

## Quickstart

```bash
git clone https://github.com/httpstalha/HostelManager.git
cd HostelManager
pip install -r requirements.txt
pip install -e .

# Run the test suite and the offline evaluation
python -m pytest -q
python eval/run_eval.py
python scripts/check_data.py
```

### CLI

```bash
hostelmanager occupancy
hostelmanager dues --unpaid
hostelmanager reminder STU-001
hostelmanager complaints
hostelmanager allocate-demo
```

### API

```bash
uvicorn hostelmanager.api:app --reload
# open http://127.0.0.1:8000/docs
```

| Method | Endpoint | Purpose |
| --- | --- | --- |
| GET | `/health` | Service and seed status |
| GET | `/rooms` | Rooms with occupancy and free beds |
| GET | `/students` | Residents, beds and waitlist flags |
| GET | `/occupancy` | Occupancy overall and per floor |
| POST | `/allocate` | Allocate a bed (or waitlist when full) |
| GET | `/dues?only_unpaid=true` | Monthly dues with balances |
| POST | `/payments` | Record a (partial) payment |
| GET / POST | `/complaints` | List / file complaints (auto category + priority) |
| GET | `/analytics` | Dashboard summary + revenue forecast |
| GET | `/reminder-preview/{student_id}` | Roman Urdu reminder text |
| GET | `/mess/menu` | Weekly mess menu |
| GET | `/visitors/inside` | Visitors currently inside |

### Dashboard

```bash
streamlit run app.py
```

### Docker

```bash
docker compose up --build
# API on :8000, dashboard on :8501
```

## Example output

```text
$ hostelmanager occupancy
Al-Noor Boys Hostel (sample)
Beds: 33/33 occupied (100%), waitlist: 3
  Floor 0: 9/9 (100%)
  Floor 1: 12/12 (100%)
  Floor 2: 12/12 (100%)

$ hostelmanager reminder STU-004
Assalamualaikum <student name>, Al-Noor Boys Hostel (sample) ki taraf se yaad dehani hai.
Aap ke 2026-12 ke dues ka baqaya Rs <amount> hai (kul Rs <total>, late fee Rs <fee>).
Baraye meharbani 2026-12-10 tak adaigi kar dein. Shukriya!
```

## Project structure

```text
HostelManager/
├── app.py                     # Streamlit dashboard (guarded imports)
├── data/                      # sample_rooms.csv, sample_students.csv, sample_payments.csv
├── eval/run_eval.py           # deterministic offline evaluation checks
├── scripts/check_data.py      # validates the bundled sample CSVs
├── src/hostelmanager/
│   ├── models.py              # rooms, students, allocation, waitlist, compatibility
│   ├── billing.py             # dues, payments, late fees, arrears, refunds, reminders
│   ├── complaints.py          # categories, keyword priority, SLA, lifecycle
│   ├── operations.py          # mess menu/cost split, visitors, leave requests
│   ├── analytics.py           # occupancy, revenue, forecast, dashboard summary
│   ├── dataio.py              # CSV import/export with collected row errors
│   ├── sample.py              # seeded synthetic data + demo state
│   ├── schemas.py             # Pydantic API schemas
│   ├── api.py                 # FastAPI app (in-memory seeded store)
│   └── cli.py                 # offline CLI
└── tests/                     # pytest suite (models, billing, complaints,
                               # operations, analytics, dataio, API, CLI)
```

## How it works

- **Allocation** ranks rooms with a free bed by average roommate-compatibility with current occupants (empty rooms get a neutral score, so compatible partly-filled rooms fill first and whole rooms stay free for groups). Amenity preferences filter the ranking; if nothing fits, the student joins the waitlist and is promoted automatically on the next suitable checkout.
- **Billing** generates dues from live allocations: rent comes from the room, mess only for opted-in students, and the hostel-wide utilities bill is split equally with the rounding remainder assigned deterministically so shares always sum exactly. Late fee accrues per day after the due date on the unpaid balance, capped per month, and is waived once the subtotal is fully paid.
- **Complaint triage** is rule-based and transparent: keyword tables for English and Roman Urdu map text to a category and priority, which sets the SLA clock. No black box — a warden can read exactly why a complaint is urgent.
- **Sample data** is generated from a fixed seed (Pakistani names, universities and cities), so the API, dashboard, CLI, tests and eval all see identical, reproducible data offline.

## Configuration

Copy `.env.example` to `.env` to override defaults such as hostel name, mess fee and late-fee rate/cap. No external APIs or keys are required.

## Roadmap

- SQLite persistence layer behind the same core models
- Printable monthly dues slips and a warden's summary report
- SMS/WhatsApp sending integration for reminders (preview already built)
- Multi-hostel support for owners running several buildings

## License

MIT — see [LICENSE](LICENSE). Built by [Muhammad Talha Mazhar](https://github.com/httpstalha).
