import os
import tempfile
import unittest
from unittest.mock import patch
from fastapi.testclient import TestClient
from altyn import core, residence
from altyn.store import Store
from altyn.auth import Accounts
from altyn.main import app
from test_core import fixture

class ResidenceTests(unittest.TestCase):
    def test_rotation_does_not_check_in_or_out(self):
        with tempfile.TemporaryDirectory() as t, patch.dict(os.environ,{"ALTYN_DB":t+"/test.db"}):
            st=Store();st.seed(fixture())
            acc=Accounts();acc.provision("admin","test-admin-password","admin")
            h={"Authorization":"Bearer "+acc.login("admin","test-admin-password")["access_token"]}
            with TestClient(app) as c:
                r=c.post("/api/v1/allocation/commit",headers=h,json={"revision":0,"rotation_id":"2026-12-12"})
                self.assertEqual(r.status_code,200,r.text)
                rev,s=st.load()
                self.assertEqual(residence.status(s,"1")["status"],"checkout_pending")
                self.assertEqual(residence.status(s,"2")["status"],"awaiting_checkin")
                self.assertEqual(c.post("/api/v1/occupancy/check-in",headers=h,json={"person_id":"2","revision":rev}).status_code,409)
                self.assertEqual(st.load()[0],rev)
                self.assertEqual(c.post("/api/v1/occupancy/check-out",headers=h,json={"person_id":"1","revision":rev}).status_code,200)
                self.assertEqual(c.post("/api/v1/occupancy/check-in",headers=h,json={"person_id":"2","revision":rev+1}).status_code,200)
                self.assertEqual(c.get("/api/v1/occupancy/actual",headers=h).json()[0]["id"],"2")
    def test_confirm_move_keeps_physical_until_confirmation(self):
        s=fixture();s["rooms"]["r2"]={**s["rooms"]["r"],"id":"r2"}
        s["beds"]["b2"]={"id":"b2","room_id":"r2","reserved":[]}
        residence.initialize(s);core.move(s,"1","b2")
        self.assertEqual(residence.status(s,"1")["status"],"move_pending")
        self.assertTrue(residence.confirm_move(s,"1"))
        self.assertEqual(residence.actual(s)["1"]["bed_id"],"b2")
    def test_preview_does_not_change_physical(self):
        s=fixture();residence.initialize(s)
        after,_=core.preview(s,"2026-12-12")
        self.assertEqual(residence.actual(after),residence.actual(s))
