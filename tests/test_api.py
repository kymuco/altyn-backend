import hashlib
import json
import os
import tempfile
import unittest
from unittest.mock import patch
from fastapi.testclient import TestClient
from altyn.main import app
from altyn.store import Store
from altyn.auth import Accounts
from test_core import fixture

class APITests(unittest.TestCase):
    def test_login_and_booking_capacity(self):
        with tempfile.TemporaryDirectory() as t:
            db=t+"/test.db"
            state=fixture()
            state["sport_policy"]={"require_on_site":False}
            state["facilities"]={"f":{"id":"f","name":"Gym","camp":state["employees"]["1"]["camp"],"capacity":1}}
            state["schedule"]=[{"id":"1","facility_id":"f","weekday":"Чт","start":"17:00","end":"18:00","type":"Gym"}]
            Store(db).seed(state)
            accounts=Accounts(Store(db))
            for i in (1,2): accounts.provision(str(i),"test-password-123","worker",str(i))
            with patch.dict(os.environ,{"ALTYN_DB":db}):
                c=TestClient(app)
                def login(i):
                    r=c.post("/api/v1/auth/login",json={"username":str(i),"password":"test-password-123"})
                    self.assertEqual(r.status_code,200)
                    return {"Authorization":"Bearer "+r.json()["access_token"]}
                a,b=login(1),login(2)
                self.assertEqual(c.get("/api/v1/me/status",headers=a).status_code,200)
                self.assertEqual(c.get("/api/v1/employees",headers=a).status_code,403)
                payload={"session_id":"2026-12-10:1"}
                first=c.post("/api/v1/sports/bookings",headers=a,json=payload)
                self.assertEqual(first.status_code,200)
                self.assertEqual(c.post("/api/v1/sports/bookings",headers=b,json=payload).status_code,409)
                url="/api/v1/sports/bookings/"+first.json()["id"]
                self.assertEqual(c.delete(url,headers=b).status_code,403)
                self.assertEqual(c.delete(url,headers=a).status_code,200)
                self.assertEqual(c.post("/api/v1/sports/bookings",headers=b,json=payload).status_code,200)
