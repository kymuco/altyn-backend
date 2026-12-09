import io
import tempfile
import unittest
import zipfile
from pathlib import Path
from unittest.mock import patch
from fastapi.testclient import TestClient
from altyn import core, residence, sports
from altyn.auth import Accounts
from altyn.main import app
from altyn.store import Store
from test_core import fixture
from test_resolution import extra
from make_case_fixture import make_archive

class AuditRegressionTests(unittest.TestCase):
    def test_unrelated_workers_cannot_share_reservation(self):
        s=fixture()
        for p in s["employees"].values(): p["partner"]=""
        s["stays"].clear()
        self.assertIn("UNRELATED_BED_RESERVATION",[x["reason"] for x in core.validate_state(s)])

    def test_absent_pair_profile_compatibility(self):
        for key,value in (("shift",core.NIGHT),("camp",core.HIGH),("sex",core.WOMAN)):
            with self.subTest(key=key):
                s=fixture();s["stays"].clear();s["employees"]["2"][key]=value
                self.assertIn("PARTNER_PROFILE_CONFLICT",[x["reason"] for x in core.validate_state(s)])

    def test_import_rejects_overlapping_facility_schedule(self):
        with tempfile.TemporaryDirectory() as t:
            path=Path(t)/"case.zip";make_archive(path)
            out=io.BytesIO()
            with zipfile.ZipFile(path) as src,zipfile.ZipFile(out,"w") as dst:
                for n in src.namelist():
                    raw=src.read(n)
                    if n=="спорт_расписание.csv":
                        raw+=("Чт;21:30;22:30;Фитнес-зал;"+core.PIONEER+";Свободное\n").encode()
                    dst.writestr(n,raw)
            with self.assertRaisesRegex(ValueError,"SPORT_SCHEDULE_OVERLAP"):
                core.import_archive(out.getvalue())

    def test_existing_overlapping_slots_cannot_exceed_physical_capacity(self):
        s=fixture();s["sport_policy"]={"require_on_site":False}
        s["facilities"]={"f":dict(id="f",name="Gym",camp=core.PIONEER,capacity=1)}
        s["schedule"]=[dict(id="1",facility_id="f",weekday="Чт",start="17:00",end="18:00",type="Gym"),
                       dict(id="2",facility_id="f",weekday="Чт",start="17:30",end="18:30",type="Gym")]
        sports.book(s,"1","2026-12-10:1")
        self.assertEqual(sports.session(s,"2026-12-10:2")["available"],0)
        with self.assertRaisesRegex(ValueError,"SESSION_FULL"):
            sports.book(s,"2","2026-12-10:2")

    def test_physical_validation_reports_double_occupancy(self):
        s=fixture();residence.initialize(s)
        s["actual_stays"]["2"]={**s["actual_stays"]["1"],"id":"2"}
        self.assertIn("DOUBLE_OCCUPANCY",[x["reason"] for x in residence.validate_actual(s)])
        self.assertIn("PARTNER_SIMULTANEOUS_STAY",[x["reason"] for x in residence.validate_actual(s)])

    def test_pending_move_is_not_a_physical_violation(self):
        s=fixture();extra(s);residence.initialize(s)
        core.move(s,"1","b2")
        self.assertEqual(residence.validate_actual(s),[])

    def test_move_requires_current_revision_and_validation_checks_actual(self):
        with tempfile.TemporaryDirectory() as t,patch.dict("os.environ",{"ALTYN_DB":t+"/test.db"}):
            s=fixture();extra(s);Store().seed(s)
            acc=Accounts();acc.provision("admin","test-admin-password","admin")
            h={"Authorization":"Bearer "+acc.login("admin","test-admin-password")["access_token"]}
            with TestClient(app) as c:
                url="/api/v1/allocation/move";p={"employee_id":"1","bed_id":"b2"}
                self.assertEqual(c.post(url,headers=h,json=p).status_code,422)
                with Store().edit() as state: state["date"]="2026-12-11"
                before=Store().load()
                self.assertEqual(c.post(url,headers=h,json={**p,"revision":0}).status_code,409)
                self.assertEqual(Store().load(),before)
                self.assertEqual(c.post(url,headers=h,json={**p,"revision":1}).status_code,200)
                with Store().edit() as state:
                    state["actual_stays"]["2"]={**state["actual_stays"]["1"],"id":"2"}
                report=c.get("/api/v1/validation",headers=h).json()
                self.assertFalse(report["valid"])
                self.assertIn("DOUBLE_OCCUPANCY",[x["reason"] for x in report["physical_violations"]])
