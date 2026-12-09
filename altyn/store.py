"""Versioned relational storage; domain objects retain the existing in-memory contract."""
import json
import os
import sqlite3
from contextlib import contextmanager, closing

# Each collection has its own table. Domain-specific optional attributes remain JSON.
# Table/column names below are constants, never request-controlled.
SCHEMA = (
    "CREATE TABLE IF NOT EXISTS state (id INTEGER PRIMARY KEY CHECK(id=1), revision INTEGER NOT NULL, payload TEXT NOT NULL)",
    "CREATE TABLE IF NOT EXISTS storage_version (id INTEGER PRIMARY KEY CHECK(id=1), version INTEGER NOT NULL)",
    "CREATE TABLE IF NOT EXISTS employees (id TEXT PRIMARY KEY, ordinal INTEGER NOT NULL, camp TEXT NOT NULL, shift TEXT NOT NULL, sex TEXT NOT NULL, extra TEXT NOT NULL)",
    "CREATE TABLE IF NOT EXISTS rooms (id TEXT PRIMARY KEY, ordinal INTEGER NOT NULL, camp TEXT NOT NULL, building TEXT NOT NULL, status TEXT NOT NULL, capacity INTEGER NOT NULL CHECK(capacity>0), extra TEXT NOT NULL)",
    "CREATE TABLE IF NOT EXISTS beds (id TEXT PRIMARY KEY, ordinal INTEGER NOT NULL, room_id TEXT NOT NULL REFERENCES rooms(id), extra TEXT NOT NULL)",
    "CREATE TABLE IF NOT EXISTS bed_reservations (bed_id TEXT NOT NULL REFERENCES beds(id), employee_id TEXT NOT NULL UNIQUE REFERENCES employees(id), ordinal INTEGER NOT NULL CHECK(ordinal IN (0,1)), PRIMARY KEY(bed_id,ordinal))",
    "CREATE TABLE IF NOT EXISTS guests (id TEXT PRIMARY KEY, ordinal INTEGER NOT NULL, start TEXT NOT NULL, end TEXT NOT NULL CHECK(end>start), extra TEXT NOT NULL)",
    "CREATE TABLE IF NOT EXISTS stays (id TEXT PRIMARY KEY, ordinal INTEGER NOT NULL, bed_id TEXT NOT NULL UNIQUE REFERENCES beds(id), kind TEXT NOT NULL CHECK(kind IN ('employee','guest')), start TEXT NOT NULL, end TEXT NOT NULL CHECK(end>start), employee_id TEXT REFERENCES employees(id), guest_id TEXT REFERENCES guests(id), extra TEXT NOT NULL, CHECK((kind='employee' AND employee_id IS NOT NULL AND employee_id=id AND guest_id IS NULL) OR (kind='guest' AND guest_id IS NOT NULL AND guest_id=id AND employee_id IS NULL)))",
    "CREATE TABLE IF NOT EXISTS facilities (id TEXT PRIMARY KEY, ordinal INTEGER NOT NULL, camp TEXT NOT NULL, capacity INTEGER NOT NULL CHECK(capacity>0), extra TEXT NOT NULL)",
    "CREATE TABLE IF NOT EXISTS schedule (id TEXT PRIMARY KEY, ordinal INTEGER NOT NULL, facility_id TEXT NOT NULL REFERENCES facilities(id), extra TEXT NOT NULL)",
    "CREATE TABLE IF NOT EXISTS bookings (id TEXT PRIMARY KEY, ordinal INTEGER NOT NULL, employee_id TEXT NOT NULL REFERENCES employees(id), session_id TEXT NOT NULL, status TEXT NOT NULL CHECK(status IN ('booked','waitlist','attended','cancelled')), extra TEXT NOT NULL)",
    "CREATE UNIQUE INDEX IF NOT EXISTS one_active_booking ON bookings(employee_id,session_id) WHERE status!='cancelled'",
    "CREATE TABLE IF NOT EXISTS maintenance (id TEXT PRIMARY KEY, ordinal INTEGER NOT NULL, room_id TEXT NOT NULL REFERENCES rooms(id), status TEXT NOT NULL, extra TEXT NOT NULL)",
    "CREATE TABLE IF NOT EXISTS rotations (id TEXT PRIMARY KEY, ordinal INTEGER NOT NULL, extra TEXT NOT NULL)",
    "CREATE INDEX IF NOT EXISTS rooms_camp ON rooms(camp,building)",
    "CREATE INDEX IF NOT EXISTS beds_room ON beds(room_id)",
    "CREATE INDEX IF NOT EXISTS bookings_session ON bookings(session_id,status)",
)
FIELDS = {
    "employees": ("camp","shift","sex"),
    "rooms": ("camp","building","status","capacity"),
    "beds": ("room_id",),
    "guests": ("start","end"),
    "stays": ("bed_id","kind","start","end"),
    "facilities": ("camp","capacity"),
    "schedule": ("facility_id",),
    "bookings": ("employee_id","session_id","status"),
    "maintenance": ("room_id","status"),
    "rotations": (),
}
def dump(x):
    return json.dumps(x,ensure_ascii=False,separators=(",",":"))

class Store:
    def __init__(self,path=None):
        self.path=path or os.getenv("ALTYN_DB","altyn.db")
        with closing(self.connect()) as db, db:
            # An initialized database needs no write lock for ordinary reads.
            if db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='storage_version'").fetchone():
                version=db.execute("SELECT version FROM storage_version WHERE id=1").fetchone()
                if version is not None:
                    if version!=(2,): raise RuntimeError("UNSUPPORTED_STORAGE_VERSION")
                    return
            db.execute("BEGIN IMMEDIATE")
            for sql in SCHEMA: db.execute(sql)
            version=db.execute("SELECT version FROM storage_version WHERE id=1").fetchone()
            if version is None:
                row=db.execute("SELECT revision,payload FROM state WHERE id=1").fetchone()
                if row:
                    self._write(db,row[0],json.loads(row[1]))
                db.execute("INSERT INTO storage_version VALUES(1,2)")
            elif version!=(2,):
                raise RuntimeError("UNSUPPORTED_STORAGE_VERSION")
    def connect(self):
        db=sqlite3.connect(self.path,timeout=15)
        db.execute("PRAGMA journal_mode=WAL")
        db.execute("PRAGMA foreign_keys=ON")
        return db
    def _write(self,db,rev,s):
        # Whole-state replacement inside one transaction; never expose partial rows.
        if set(s["employees"]) & set(s["guests"]):
            raise ValueError("DUPLICATE_PERSON_ID")
        db.execute("DELETE FROM bed_reservations")
        for table in reversed(tuple(FIELDS)): db.execute("DELETE FROM "+table)
        for table,fields in FIELDS.items():
            collection=s[table]
            entries=((r["id"],r) for r in collection) if table=="schedule" else collection.items()
            for ordinal,(id,row) in enumerate(entries):
                if table!="rotations" and row.get("id")!=id: raise ValueError("ENTITY_ID_MISMATCH")
                omit=set(fields)|({"id"} if table!="rotations" else set())
                if table=="beds": omit.add("reserved")
                extra={k:v for k,v in row.items() if k not in omit}
                names=["id","ordinal",*fields,"extra"]
                vals=[id,ordinal,*(row[k] for k in fields),dump(extra)]
                if table=="stays":
                    names+=["employee_id","guest_id"]
                    vals += [id if row["kind"]=="employee" else None,id if row["kind"]=="guest" else None]
                db.execute("INSERT INTO "+table+"("+",".join(names)+") VALUES("+",".join("?" for _ in names)+")",vals)
        for id,b in s["beds"].items():
            for ordinal,employee in enumerate(b["reserved"]):
                db.execute("INSERT INTO bed_reservations VALUES(?,?,?)",(id,employee,ordinal))
        meta={k:v for k,v in s.items() if k not in FIELDS}
        db.execute("INSERT INTO state VALUES(1,?,?) ON CONFLICT(id) DO UPDATE SET revision=excluded.revision,payload=excluded.payload",(rev,dump(meta)))
    def seed(self,state):
        with closing(self.connect()) as db, db:
            db.execute("BEGIN IMMEDIATE")
            if db.execute("SELECT 1 FROM state WHERE id=1").fetchone(): raise ValueError("STATE_ALREADY_SEEDED")
            self._write(db,0,state)
    def load(self,db=None):
        if db is None:
            with closing(self.connect()) as conn, conn:
                conn.execute("BEGIN")
                return self.load(conn)
        row=db.execute("SELECT revision,payload FROM state WHERE id=1").fetchone()
        if row is None: raise LookupError("Import initial data first")
        s=json.loads(row[1])
        for table,fields in FIELDS.items():
            collection={}
            for r in db.execute("SELECT id,"+(",".join(fields)+"," if fields else "")+"extra FROM "+table+" ORDER BY ordinal"):
                id=r[0]
                item=json.loads(r[-1])
                item.update(zip(fields,r[1:-1]))
                if table!="rotations": item["id"]=id
                if table=="beds": item["reserved"]=[]
                collection[id]=item
            s[table]=list(collection.values()) if table=="schedule" else collection
        for bed_id,employee in db.execute("SELECT bed_id,employee_id FROM bed_reservations ORDER BY bed_id,ordinal"):
            s["beds"][bed_id]["reserved"].append(employee)
        return row[0],s
    @contextmanager
    def edit(self,expected=None):
        db=self.connect()
        try:
            db.execute("BEGIN IMMEDIATE")
            rev,s=self.load(db)
            if expected is not None and rev!=expected: raise ValueError("STALE_REVISION")
            original=json.dumps(s,ensure_ascii=False,sort_keys=True)
            yield s
            if json.dumps(s,ensure_ascii=False,sort_keys=True)!=original:
                self._write(db,rev+1,s)
            db.commit()
        except BaseException:
            db.rollback()
            raise
        finally:
            db.close()
