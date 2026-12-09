import os
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from unittest.mock import patch
from fastapi.testclient import TestClient
from altyn.auth import Accounts
from altyn.main import app
from altyn.store import Store
from test_core import fixture

class SecurityTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.db=self.temp.name+"/test.db"
        self.env=patch.dict(os.environ,{"ALTYN_DB":self.db})
        self.env.start();self.addCleanup(self.env.stop)
        s=fixture()
        s["sport_policy"]={"require_on_site":False}
        s["facilities"]={"f":{"id":"f","name":"Gym","camp":s["employees"]["1"]["camp"],"capacity":1}}
        s["schedule"]=[{"id":"1","facility_id":"f","weekday":"Чт","start":"17:00","end":"18:00","type":"Gym"}]
        Store(self.db).seed(s)
        self.accounts=Accounts()
        self.accounts.provision("admin","admin-test-password","admin")
        for id in ("1","2"): self.accounts.provision(id,"worker-test-password","worker",id)

    def token(self,id,pw="worker-test-password"):
        return self.accounts.login(id,pw)["access_token"]

    def test_persistent_session_and_revocation(self):
        t=self.token("1")
        self.assertEqual(Accounts().identify(t)["employee_id"],"1")
        with TestClient(app) as c:
            h={"Authorization":"Bearer "+t}
            self.assertEqual(c.post("/api/v1/auth/logout",headers=h).status_code,200)
            self.assertEqual(c.get("/api/v1/me/status",headers=h).status_code,401)
        t=self.token("1")
        self.accounts.provision("1","new-worker-password","worker","1")
        self.assertIsNone(Accounts().identify(t))
        self.assertIsNone(self.accounts.login("1","worker-test-password"))
    def test_invalid_account_rejected(self):
        with self.assertRaises(ValueError): self.accounts.provision("bad","long-test-password","worker","missing")
        with self.assertRaises(ValueError): self.accounts.provision("admin","1234","admin")
        self.assertIsNone(self.accounts.login("unknown","worker-test-password"))
    def test_concurrent_last_place(self):
        tokens=[self.token("1"),self.token("2")]
        def attempt(t):
            with TestClient(app) as c:
                return c.post("/api/v1/sports/bookings",headers={"Authorization":"Bearer "+t},json={"session_id":"2026-12-10:1"}).status_code
        with ThreadPoolExecutor(max_workers=2) as pool:
            self.assertEqual(sorted(pool.map(attempt,tokens)),[200,409])
        s=Store(self.db).load()[1]
        self.assertEqual(len(s["bookings"]),1)
        self.assertIn(s["history"][-1]["actor"],("1","2"))
    def test_invalid_workbook_no_mutation(self):
        token=self.token("admin","admin-test-password")
        before=Store(self.db).load()
        with TestClient(app) as c:
            r=c.post("/api/v1/rotations/import",headers={"Authorization":"Bearer "+token},files={"file":("bad.xlsx",b"not a zip")})
            self.assertEqual(r.status_code,422)
        self.assertEqual(Store(self.db).load(),before)
    def test_idempotent_book_does_not_bump_revision(self):
        token=self.token("1")
        with TestClient(app) as c:
            h={"Authorization":"Bearer "+token}; p={"session_id":"2026-12-10:1"}
            self.assertEqual(c.post("/api/v1/sports/bookings",headers=h,json=p).status_code,200)
            rev=Store(self.db).load()[0]
            self.assertEqual(c.post("/api/v1/sports/bookings",headers=h,json=p).status_code,200)
            self.assertEqual(Store(self.db).load()[0],rev)
