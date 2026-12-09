import json
import sqlite3
import tempfile
import unittest
from pathlib import Path
from contextlib import closing
from altyn.store import Store
from test_core import fixture

class RelationalTests(unittest.TestCase):
    def setUp(self):
        t=tempfile.TemporaryDirectory();self.addCleanup(t.cleanup)
        self.path=Path(t.name)/"legacy.db"
    def legacy(self,s):
        with closing(sqlite3.connect(self.path)) as db,db:
            db.execute("CREATE TABLE state (id INTEGER PRIMARY KEY, revision INTEGER NOT NULL,payload TEXT NOT NULL)")
            db.execute("INSERT INTO state VALUES(1,7,?)",(json.dumps(s),))
    def test_migrate_preserves_snapshot_and_revision(self):
        s=fixture();self.legacy(s)
        st=Store(self.path)
        self.assertEqual(st.load(),(7,s))
        with closing(st.connect()) as db:
            self.assertEqual(db.execute("SELECT version FROM storage_version").fetchone(),(2,))
            self.assertNotIn("employees",json.loads(db.execute("SELECT payload FROM state").fetchone()[0]))
            self.assertEqual(db.execute("SELECT count(*) FROM employees").fetchone(),(2,))
            self.assertEqual(db.execute("PRAGMA foreign_key_check").fetchall(),[])
        self.assertEqual(Store(self.path).load(),(7,s))
    def test_failed_migration_leaves_original(self):
        s=fixture();s["stays"]["1"]["bed_id"]="unknown";self.legacy(s)
        with self.assertRaises(sqlite3.IntegrityError): Store(self.path)
        with closing(sqlite3.connect(self.path)) as db:
            self.assertEqual(json.loads(db.execute("SELECT payload FROM state").fetchone()[0]),s)
            self.assertIsNone(db.execute("SELECT name FROM sqlite_master WHERE name='storage_version'").fetchone())
    def test_duplicate_occupancy_rolled_back(self):
        s=fixture();st=Store(self.path);st.seed(s)
        with self.assertRaises(sqlite3.IntegrityError):
            with st.edit() as changed: changed["stays"]["2"]={**changed["stays"]["1"],"id":"2"}
        self.assertEqual(st.load(),(0,s))
    def test_fk_and_reservation_constraints(self):
        s=fixture();st=Store(self.path);st.seed(s)
        with self.assertRaises(sqlite3.IntegrityError):
            with st.edit() as changed: changed["beds"]["b"]["reserved"].append("1")
        self.assertEqual(st.load(),(0,s))
        with self.assertRaises(sqlite3.IntegrityError):
            with st.edit() as changed: changed["beds"]["b"]["room_id"]="unknown"
        self.assertEqual(st.load(),(0,s))
    def test_snapshot_read_is_consistent(self):
        s=fixture();st=Store(self.path);st.seed(s)
        with closing(st.connect()) as db:
            db.execute("BEGIN")
            self.assertEqual(st.load(db),(0,s))
            with st.edit() as changed: changed["date"]="2026-12-11";changed["employees"]["1"]["name"]="New"
            self.assertEqual(st.load(db),(0,s))
        self.assertEqual(st.load()[0],1)
        self.assertEqual(st.load()[1]["employees"]["1"]["name"],"New")
