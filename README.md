# Altyn Core v0.1 — development draft

Python / FastAPI / SQLite. Shared backend for Altyn Control and Altyn Life.
No competition data, passwords or personal data are committed.

## Start (Python 3.11+)

    python -m venv .venv
    # activate the virtual environment
    pip install -r requirements.txt
    python -m altyn.seed "Материалы_Разработка_продукта.zip"
    python -m unittest discover -s tests -v
    python -m uvicorn altyn.main:app --host 127.0.0.1 --port 8000

Seed once into a new DB; ALTYN_DB selects its path. Re-seeding an existing DB fails.
Open http://127.0.0.1:8000/docs for OpenAPI. For LAN access use --host 0.0.0.0
only on a trusted network with firewall and TLS/reverse proxy as appropriate.

## Accounts

Set ALTYN_ACCOUNTS to a JSON object mapping usernames to objects with
password_sha256 (hex SHA-256 of a **long randomly generated** password),
role (admin, manager, worker, master, instructor), and employee_id for workers.
No default account. POST /api/v1/auth/login with username/password; send the
returned token as Authorization: Bearer TOKEN. Tokens expire after 12 hours,
are process-local, and are invalidated on restart. Use one Uvicorn worker.
This is a demo auth mechanism, not production identity management.

## Scope

- Seven CSV adapters and all supplied rotation workbooks, normalized identifiers,
  date parsing, initial occupancy, facilities, and guest data.
- Versioned persistent state, serialized writes, preview/commit with revision
  guard, deterministic bed selection, conflict reasons, conservative fixed beds.
- Camp/room/gender/shift/repair/occupancy rules, manual movement subject to rules.
- Date-based sport sessions, camp-scoped worker access, atomic capacity checks,
  cancellation and attendance.
- Room status, maintenance requests, summary, forecast and audit.

## Explicit limitations / open requirements

This is an initial implementation, not acceptance-certified. A rotation commit
updates the modeled occupancy (not a separate physical check-in workflow).
Guests are reconciled daily in modeled rotation previews and daily forecasts.
Guest-only day advancement is not committed separately yet; future bookings
are projected, not guaranteed reserved against arbitrary future edits. Manual
movement can rebind a fixed pair to a compatible vacant unreserved bed.
Automatic allocation keeps a valid fixed bed; if unavailable, it may rebind both partners to a compatible free unreserved bed without moving another resident. Global optimization remains open. Building specialization beyond gender, guest and L1/L2 is
not enforced pending confirmation. Existing dataset inconsistencies need explicit
reporting. No full CRUD for employees, shifts, reservations or sport schedules yet.
No repair assignee workflow, per-camp admin permissions,
production authentication, durable sessions, HTTPS deployment or frontend yet.
Audit is basic; not immutable and does not capture every operation.
The model uses date intervals with exclusive checkout day. Initial date is the
provided snapshot date. Do not expose this development API to the public internet.

## Integration

All business endpoints are prefixed /api/v1. OpenAPI at /openapi.json.
Mobile: /auth/login, /me/status, /sports/sessions?on=YYYY-MM-DD,
/me/bookings, POST /sports/bookings, DELETE /sports/bookings/{id}.
Admin: /overview, /rooms, /beds, /employees, /occupancy, /rotations,
POST /rotations/import (multipart), /allocation/preview, /allocation/commit,
/allocation/move, /forecast, /forecast/daily?until=YYYY-MM-DD, /validation, /maintenance, /guest-bookings, /audit.
Preview returns revision; commit requires rotation_id, revision, and explicit
accept_unresolved=true if there are conflicts. Preview never mutates the DB.

## Acceptance check against local competition archive

    python -m altyn.acceptance "Материалы_Разработка_продукта.zip"

Prints only counts and rule violations by type; exits nonzero on rule violations.
Unallocated people are reported separately (not silently forced into invalid beds).
The original archive is never uploaded by CI. Daily forecasts are pure simulations.

### Resolve failed arrivals

GET /api/v1/allocation/conflicts/{employee_id}/options returns compatible bed IDs and revision for an active failed arrival. POST /api/v1/allocation/resolve with employee_id, bed_id, revision commits a validated placement. Historical conflicts remain in the audit data with resolved=true. Expired or departed arrivals cannot be resolved. A partner already in residence blocks reassignment; no other resident is evicted.

### Repair scenario

POST /api/v1/simulation/repair with room_id previews evacuation of an occupied room.
It returns revision, feasible, proposed moves, conflicts, capacity before/after,
and remaining fixed reservations. POST /api/v1/simulation/repair/commit with
room_id and revision recalculates and atomically applies a feasible plan. No
partial plan is committed. An absent pair may retain its reservation in the
closed room until the next allocation; the preview exposes this risk. The
algorithm is conservative and greedy, not proof of global infeasibility.
