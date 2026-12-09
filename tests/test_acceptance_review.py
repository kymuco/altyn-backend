import io
import os
import tempfile
import unittest
import zipfile
from pathlib import Path
from unittest.mock import patch
from fastapi.testclient import TestClient
from altyn import core, residence
from altyn.auth import Accounts
from altyn.main import app
from altyn.store import Store
from test_core import fixture
from make_case_fixture import make_archive

def two_beds():
    s=fixture()
    s["rooms"]["r2"]={**s["rooms"]["r"],"id":"r2"}
    s["beds"]["b2"]={"id":"b2","room_id":"r2","reserved":[]}
    return s

class AcceptanceReviewTests(unittest.TestCase):
    def test_validator_rejects_simultaneous_unreserved_partners(self):
        s=two_beds()
        s["beds"]["b"]["reserved"]=[]
        s["stays"]["2"]={**s["stays"]["1"],"id":"2","bed_id":"b2"}
        self.assertIn("PARTNER_SIMULTANEOUS_STAY",[x["reason"] for x in core.validate_state(s)])

    def test_checkin_rejects_partner_still_present_on_another_bed(self):
        s=two_beds()
        residence.initialize(s)
        s,_=core.preview(s,"2026-12-12")
        core.move(s,"2","b2")
        with self.assertRaisesRegex(ValueError,"PARTNER_PHYSICALLY_PRESENT"):
            residence.check_in(s,"2")
        self.assertTrue(residence.check_out(s,"1"))
        self.assertTrue(residence.check_in(s,"2"))

    def test_admin_beds_and_camp_summary_distinguish_physical_and_planned(self):
        s=two_beds()
        residence.initialize(s)
        s,_=core.preview(s,"2026-12-12")
        core.move(s,"2","b2")
        with tempfile.TemporaryDirectory() as t,patch.dict(os.environ,{"ALTYN_DB":t+"/test.db"}):
            Store().seed(s)
            acc=Accounts();acc.provision("admin","test-admin-password","admin")
            h={"Authorization":"Bearer "+acc.login("admin","test-admin-password")["access_token"]}
            with TestClient(app) as c:
                beds={b["id"]:b for b in c.get("/api/v1/beds",headers=h).json()}
                self.assertEqual(beds["b"].get("actual_stay",{}).get("id"),"1")
                self.assertIsNone(beds["b"]["planned_stay"])
                self.assertFalse(beds["b"]["available"])
                self.assertEqual(beds["b2"]["planned_stay"]["id"],"2")
                self.assertIsNone(beds["b2"]["actual_stay"])
                self.assertEqual(c.get("/api/v1/rooms/r",headers=h).json()["beds"][0]["actual_stay"]["id"],"1")
                camp=c.get("/api/v1/overview",headers=h).json()["camps"][0]
                self.assertEqual(camp["physical_occupied"],1)
                self.assertEqual(camp["physical_free"],1)
                self.assertEqual(camp["unallocated_free"],0)

    def test_archive_supports_another_snapshot_date(self):
        with tempfile.TemporaryDirectory() as t:
            path=Path(t)/"case.zip";make_archive(path)
            out=io.BytesIO()
            with zipfile.ZipFile(path) as src,zipfile.ZipFile(out,"w") as dst:
                for n in src.namelist():
                    dst.writestr(n.replace("заселение_на_10.12.2026.csv","заселение_на_11.12.2026.csv"),src.read(n))
            s=core.import_archive(out.getvalue())
            self.assertEqual(s["date"],"2026-12-11")
