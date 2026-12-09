import os
import tempfile
import unittest
from unittest.mock import patch
from fastapi.testclient import TestClient
from altyn.main import app
from altyn.auth import Accounts
from altyn.store import Store
from test_core import fixture
from altyn import core

class AdminTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.db=self.temp.name+"/test.db"
        env=patch.dict(os.environ,{"ALTYN_DB":self.db})
        env.start();self.addCleanup(env.stop)
        s=fixture()
        s["rooms"]["g"]=dict(id="g",camp=core.PIONEER,building="П4",floor=1,female=False,status="работает",capacity=1)
        s["beds"]["gb"]=dict(id="gb",room_id="g",reserved=[])
        Store(self.db).seed(s)
        acc=Accounts();acc.provision("admin","admin-test-password","admin")
        self.h={"Authorization":"Bearer "+acc.login("admin","admin-test-password")["access_token"]}
        self.c=TestClient(app)
        self.addCleanup(self.c.close)
    def test_manual_employee_and_rotation(self):
        p=dict(id="3",name="New",sex="М",department="Plant",position="Worker",camp=core.PIONEER,shift=core.DAY)
        url="/api/v1/employees"
        self.assertEqual(self.c.post(url,headers=self.h,json=p).status_code,201)
        self.assertEqual(self.c.post(url,headers=self.h,json=p).status_code,409)
        self.assertEqual(self.c.patch(url+"/3",headers=self.h,json={"name":"Updated"}).json()["name"],"Updated")
        rotation={"date":"2026-12-16","arrivals":[{"employee_id":"3","start":"2026-12-16","end":"2026-12-31"}],"departures":[]}
        r=self.c.post("/api/v1/rotations",headers=self.h,json=rotation)
        self.assertEqual(r.status_code,201,r.text)
        self.assertEqual(r.json()["arrivals"][0]["name"],"Updated")
        self.assertEqual(self.c.put("/api/v1/rotations/2026-12-16",headers=self.h,json=rotation).status_code,200)
    def test_guest_day_and_pending_rotation_guard(self):
        g=dict(id="g1",name="Guest",sex="М",organization="Company",purpose="Work",start="2026-12-11",end="2026-12-13")
        self.assertEqual(self.c.post("/api/v1/guest-bookings",headers=self.h,json=g).status_code,201)
        url="/api/v1/calendar"
        before=Store(self.db).load()
        p=self.c.post(url+"/preview",headers=self.h,json={"until":"2026-12-11"})
        self.assertEqual(p.status_code,200,p.text)
        self.assertEqual(Store(self.db).load(),before)
        r=self.c.post(url+"/commit",headers=self.h,json={"until":"2026-12-11","revision":p.json()["revision"]})
        self.assertEqual(r.status_code,200,r.text)
        self.assertEqual(Store(self.db).load()[1]["stays"]["g1"]["bed_id"],"gb")
        self.assertEqual(self.c.delete("/api/v1/guest-bookings/g1",headers=self.h).status_code,409)
        self.assertEqual(self.c.post(url+"/preview",headers=self.h,json={"until":"2026-12-12"}).status_code,409)
        self.assertEqual(self.c.post(url+"/commit",headers=self.h,json={"until":"2026-12-12","revision":p.json()["revision"]}).status_code,409)
