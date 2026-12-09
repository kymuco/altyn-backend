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

Create accounts after seeding, using interactive password entry:

    python -m altyn.accounts admin --role admin
    python -m altyn.accounts 1116 --role worker --employee-id 1116

Passwords must be at least 12 characters. No default accounts. Existing accounts
are replaced only by the local CLI; replacement revokes all their sessions.
The old ALTYN_ACCOUNTS SHA-256 configuration is no longer accepted: re-provision.
POST /api/v1/auth/login with username/password; send Authorization: Bearer TOKEN.
POST /api/v1/auth/logout revokes that token. Tokens expire after 12 hours and
survive restart; only token hashes and salted PBKDF2 password digests are stored.
Use /ready for database readiness and /health for process liveness.
Optional ALTYN_CORS_ORIGINS is a comma-separated list of explicit browser origins.
Deploy behind TLS; public internet exposure is not supported by this demo.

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

This is an initial implementation, not acceptance-certified. Rotation commits update planned occupancy; physical presence is confirmed separately by an administrator.
Guests are reconciled daily in modeled rotation previews and daily forecasts.
Guest-only day advancement has preview/commit endpoints; future bookings
are projected, not guaranteed reserved against arbitrary future edits. Manual
movement can rebind a fixed pair to a compatible vacant unreserved bed.
Automatic allocation keeps a valid fixed bed; if unavailable, it may rebind both partners to a compatible free unreserved bed without moving another resident. Global optimization remains open. Building specialization beyond gender, guest and L1/L2 is
not enforced pending confirmation. Existing dataset inconsistencies need explicit
reporting. Employee creation and descriptive edits, manual rotation creation/editing and future guest booking create/edit/cancel are supported. Changing employee allocation-critical fields, deleting employees, and editing sports schedules remain open. Explicit link/unlink operations manage compatible shift partners.
No per-camp admin permissions,
external identity integration, HTTPS deployment or frontend yet.
Audit records actors for existing domain mutations, but is not immutable and does not cover authentication activity.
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

### Administrative operations without Excel

- POST /employees: create a new employee without a shift partner; PATCH /employees/{id}: change descriptive data only. Camp, sex, shift, partner and identifiers cannot be edited casually.
- POST /rotations, PUT /rotations/{date}: create or replace a future rotation, with date and arrays of arrivals/departures containing employee_id, start, end. Register unknown employees first. Applied rotations are immutable.
- POST /guest-bookings, PATCH /guest-bookings/{id}, DELETE /guest-bookings/{id}: manage future guest reservations in the Pioneer camp. Started reservations are immutable in this API. Creation is a request for accommodation, not a guarantee of a free bed.
- POST /calendar/preview with until, POST /calendar/commit with until, revision, accept_unresolved: advance guest occupancy on days without a pending HR rotation. Cannot bypass a rotation. The modeled date is advanced explicitly by an administrator, not automatically by the wall clock.

### Sports booking policy

Default: worker must be currently in residence and session date within their stay; overlapping sessions are rejected. The optional outside-work rule (08–20 day / 20–08 night) and calendar-week limit are disabled by default pending customer confirmation. Admin can set them via PUT /api/v1/sports/policy. POST /sports/bookings accepts join_waitlist=true to opt into a persistent FIFO queue; default false retains HTTP 409 SESSION_FULL. Cancellation promotes eligible queued workers in the same transaction. Queue positions are computed on read. Attendance requires a confirmed booking on the modeled session date. Time-of-day cutoffs and instructor facility-level permissions are not yet supported. The model date is explicit, not the wall clock. Existing bookings are not retroactively cancelled when a policy changes.

### Maintenance

GET /maintenance/masters lists provisioned master usernames for admins. PUT /maintenance/{id}/assignee assigns a registered master. Masters see and update only their assigned requests. Closed requests are terminal; closing a repair ticket does not automatically reopen the room, which is a separate admin action.

### Docker (local demo)

    docker compose build
    docker compose run --rm api python -m altyn.seed /imports/Материалы_Разработка_продукта.zip
    docker compose run --rm api python -m altyn.accounts admin --role admin
    docker compose up -d

Place the case archive in a local imports/ directory first (not committed). The container stores its SQLite database in a named volume. Default host binding is 127.0.0.1:8000; set ALTYN_BIND=0.0.0.0 for trusted LAN testing only. CORS origins are configurable. No TLS is bundled. Images and dependencies need internet at build time, not runtime.

### Backup

    python -m altyn.backup /secure/path/altyn-2026-12-10.db

The destination must not exist; SQLite's online backup API includes committed WAL data. A backup includes private staff data and account hashes/sessions, so restrict filesystem access and do not publish it. For recovery stop all server processes, preserve the original DB and WAL/SHM files, verify backup integrity, use a fresh DB path and revoke restored sessions before resuming service (DELETE FROM sessions using local SQLite). No automatic restore API is exposed.

### Storage schema v2

Opening a legacy database migrates the old JSON snapshot transactionally, retaining its revision and account/session tables. Back up the DB before upgrading. A failed migration rolls back; schema v2 cannot be opened safely with old backend versions. Employees, rooms, beds, reservations, stays, guests, facilities, schedule, bookings, maintenance and rotations are separate SQL tables. Foreign keys, unique occupied beds, unique employee reservations and unique active sport bookings are enforced by SQLite. Optional attributes, rotation documents and historical metadata remain JSON. Domain code still operates on complete snapshots and writes the affected state atomically by replacing entity rows; this is not yet a fully incremental ORM persistence model.

### CI acceptance fixture

CI generates a tiny invented case archive with all seven CSV headers and two real-format XLSX rotations. It tests initial import, persistence, rotation application, guest reconciliation and reopening the database. A separate Docker job builds the image, seeds the generated archive, starts the API and checks readiness and OpenAPI. This is not a substitute for acceptance on the original 16-rotation case archive. No original case records are in the CI fixture.

### Planned vs physical residence

GET /occupancy remains the allocation plan; GET /occupancy/actual is the physically confirmed roster. POST /occupancy/check-in, /occupancy/check-out, /occupancy/confirm-move accept person_id and revision (from /overview). A planned rotation does not silently check people in or out. Legacy databases initialize physical presence from the current snapshot before their first planning mutation. Physical occupancy is stored as separate state metadata, not yet an independent normalized table. /me/status returns stay (physical), planned_stay, room, planned_room and checked_in, awaiting_checkin, checkout_pending, move_pending or not_checked_in. Check-in and confirmed moves reject occupied destination beds and incompatible roommates. To close a physically occupied room, first plan individual relocations and confirm the physical moves; closing a repair simulation cannot silently evict physical residents. Sports eligibility checks both actual presence and the planned stay. Actual confirmation uses the explicit modeled date, not real-time access control.

### Shift partners

POST /partners with first_id, second_id, optional bed_id and revision links two unpaired compatible employees. If one occupies a planned bed, the pair keeps that bed; otherwise an administrator may choose an available compatible bed. POST /partners/unlink with employee_id and revision removes both links and keeps an occupied bed assigned to its current planned resident. Operations reject mismatched actual/planned presence, existing incompatible pairs and occupied destinations. No automatic eviction or inferred pair changes. Historical HR rotation records are not rewritten.

### Capacity diagnostics

A NO_FEASIBLE_BED conflict includes capacity: free_in_eligible_zone (unoccupied modeled beds meeting static zone constraints), free_reserved_for_others, free_shift_conflict, and free_eligible_now (passes the current individual bed checks, not proof of feasible pair allocation). Counts for blocking reasons may overlap. The engine does not release another worker's reservation automatically. This diagnostic is a snapshot at the time of the failed assignment, not an optimality certificate or confirmed physical-occupancy count.

### Temporary accommodation for unpaired employees

An employee without a shift partner and without an explicit existing bed reservation receives a stay assignment, not a permanent reservation. On modeled departure the bed becomes available to the next eligible arrival; actual check-in still requires physical vacancy. Automatic assignment, manual conflict resolution and moves preserve this distinction. Existing fixed reservations (including singleton reservations) and reciprocal pairs remain protected; legacy singleton reservations are not silently reclaimed. This is a conservative product decision based on the source description of new employees as unassigned, not an explicit customer policy for all future employees.

Local acceptance against the supplied original archive, using this core: all 16 rotations, 2,068 arrivals and 2,060 departures, 32 new employees registered, 0 allocation conflicts, 0 detected rule violations at rotation boundaries, all 509 initial fixed bed reservations unchanged. This is a modeled allocation run, not full HTTP or physical check-in acceptance. No original records are committed.

### Login admission and API contract

HTTP login is limited to five attempts per exact username and thirty per ASGI peer address in fixed 60-second windows, including successful attempts. Counters persist across processes and restarts and are incremented atomically before password hashing. A blocked attempt returns HTTP 429, detail LOGIN_RATE_LIMIT, and Retry-After in seconds. Username and peer keys are hashed; expired counters are removed on subsequent login requests. Direct local account CLI operations do not use the HTTP limiter. This is an MVP abuse-control policy, not a guarantee against distributed guessing. Shared NAT or proxy addresses share a budget, and targeted short lockouts remain possible. Configure Uvicorn's trusted proxy boundary explicitly; the application never reads raw X-Forwarded-For. Use a trusted TLS reverse proxy and independent network rate limiting before internet deployment. Login result and 401/429 responses are declared in OpenAPI. No existing success response fields were removed.

### Acceptance review corrections

Initial snapshot import recognizes exactly one occupancy CSV named заселение_на_DD.MM.YYYY.csv or заселение_на_YYYY-MM-DD.csv; the date is derived from the name rather than fixed to December 10. The original naming remains supported. The independent planned-state check rejects simultaneous active shift partners and active partners without a shared reservation. Physical check-in and confirmed moves also reject a partner who is still physically present, even on another bed. GET /beds and GET /rooms/{id} include planned_stay and actual_stay; the old stay field is a planned alias. available requires no planned or actual occupant, no reservation, and an operational room. GET /overview camps include planned_occupied, planned_free, physical_occupied, physical_free and unallocated_free; legacy occupied/free are planned aliases. Physical free means usable beds without a physical occupant, not necessarily available for allocation. Forecasts continue to report modeled capacity. The actual roster is still metadata rather than a normalized constrained SQL table.

### Final acceptance through HTTP

POST /api/v1/occupancy/reconcile with revision, check_out (person ID list) and check_in (person ID list) confirms a batch atomically: all departures first, then arrivals; an invalid action rolls back the entire batch. A stale revision is rejected. The caller must confirm actual presence; the planning engine never performs this automatically.

Run strict daily acceptance locally, without uploading the source archive:

    python -m altyn.acceptance "Материалы_Разработка_продукта.zip" --rest

This runs production HTTP routes through ASGI TestClient, with a temporary isolated SQLite DB and a generated local account. It validates the planned roster against the input HR lists and guest intervals and the physical roster against the explicitly confirmed plan. It simulates punctual arrivals/departures, including dates between rotations. Only counts are printed; conflicts, roster mismatches or violations fail the run. For the core-only runner use --strict to also fail on allocation conflicts; the legacy default only fails on rule violations. The generated fixture is exercised in CI. This is not a network/client UI acceptance or a production deployment certificate.

The REST acceptance runner now imports every future Excel workbook through multipart POST /rotations/import rather than preloading the rotation table. imported_rotations reports the number of successfully uploaded workbooks. The initial CSV snapshot is still seeded locally by design.

### Audit corrections

All two-person bed reservations must consist of reciprocal shift partners, and partners must share camp, sex and working shift, even if absent. Initial imports reject invalid or overlapping same-facility schedule slots. Existing overlapping schedules cannot admit bookings above physical capacity at any instant; /validation reports invalid schedules for correction. Touching session boundaries are allowed. The validation endpoint now returns planned_violations, physical_violations and schedule_violations; the combined violations list identifies scope. Physical checks deliberately ignore future reservation metadata and permit pending moves and overdue departures; actual presence is still JSON metadata in storage v2. Manual /allocation/move now **requires revision** from /overview; stale revisions fail with 409. Update admin clients accordingly. Other previously documented deployment/security limitations remain.

### Infrastructure hardening

HTTP request bodies are limited to 1,000,000 bytes, with a 6,000,000-byte multipart envelope for rotation workbook upload (the workbook itself remains capped at 5,000,000 bytes). Oversized bodies return 413, including chunked requests. Validation errors omit raw input values. Workbook parsing runs in the worker pool. Initialized database/account schema checks no longer acquire write locks on the read path; writes remain serialized. Requirements pin direct and transitive package versions observed in Linux/Python 3.12 CI run 48284449653, Docker base image is pinned by digest and CI actions by commit. Platform-specific dependencies and wheel hashes are not fully locked; these pins do not establish absence of vulnerabilities. Keep the server behind a trusted TLS reverse proxy for non-loopback deployment, with request timeouts, concurrency and network rate limits, and restricted DB/backup access. No public deployment is configured or tested.
