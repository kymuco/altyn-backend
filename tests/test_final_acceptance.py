import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from fastapi.testclient import TestClient
from altyn.main import app
from altyn.auth import Accounts
from altyn.store import Store
from altyn import acceptance
from test_core import fixture
from make_case_fixture import make_archive

class FinalAcceptanceTests(unittest.TestCase):
    def test_batch_reconciliation_is_atomic(self):
        with tempfile.TemporaryDirectory() as t, patch.dict(os.environ,{"ALTYN_DB":t+"/test.db"}):
            Store().seed(fixture())
            acc=Accounts();acc.provision("admin","test-admin-password","admin")
            h={"Authorization":"Bearer "+acc.login("admin","test-admin-password")["access_token"]}
            with TestClient(app) as c:
                p="/api/v1"
                r=c.post(p+"/allocation/commit",headers=h,json={"rotation_id":"2026-12-12","revision":0})
                self.assertEqual(r.status_code,200,r.text)
                before=Store().load()
                url=p+"/occupancy/reconcile"
                invalid={"revision":before[0],"check_out":["1"],"check_in":["2","unknown"]}
                self.assertEqual(c.post(url,headers=h,json=invalid).status_code,409)
                self.assertEqual(Store().load(),before)
                valid={"revision":before[0],"check_out":["1"],"check_in":["2"]}
                r=c.post(url,headers=h,json=valid)
                self.assertEqual(r.status_code,200,r.text)
                self.assertEqual(r.json()["checked_out"],1)
                self.assertEqual(r.json()["checked_in"],1)
                self.assertEqual(r.json()["revision"],before[0]+1)
                self.assertEqual([x["id"] for x in c.get(p+"/occupancy/actual",headers=h).json()],["2"])
                self.assertEqual(c.post(url,headers=h,json=valid).status_code,409)
    def test_batch_rejects_duplicate_ids(self):
        with tempfile.TemporaryDirectory() as t,patch.dict(os.environ,{"ALTYN_DB":t+"/test.db"}):
            Store().seed(fixture())
            acc=Accounts();acc.provision("admin","test-admin-password","admin")
            h={"Authorization":"Bearer "+acc.login("admin","test-admin-password")["access_token"]}
            with TestClient(app) as c:
                before=Store().load()
                r=c.post("/api/v1/occupancy/reconcile",headers=h,json={"revision":0,"check_out":["1","1"],"check_in":[]})
                self.assertEqual(r.status_code,409)
                self.assertEqual(Store().load(),before)
    def test_original_format_through_http(self):
        with tempfile.TemporaryDirectory() as t:
            path=Path(t)/"case.zip";make_archive(path)
            report=acceptance.run_rest(path)
            self.assertTrue(report["passed"],report)
            self.assertEqual(report.get("imported_rotations"),2)
            self.assertEqual(report["rotations"],2)
            self.assertEqual(report["days"],17)
            self.assertEqual(report["conflict_total"],0)
            self.assertEqual(report["roster_mismatch_days"],0)
            self.assertEqual(report["physical_mismatch_days"],0)
            self.assertEqual(report["violation_total"],0)
