import os
import tempfile
import unittest
from unittest.mock import patch
from fastapi.testclient import TestClient
from altyn.auth import Accounts
from altyn.main import app
from altyn.store import Store
from test_core import fixture

class RoleBoundaryTests(unittest.TestCase):
    def setUp(self):
        t=tempfile.TemporaryDirectory(); self.addCleanup(t.cleanup)
        env=patch.dict(os.environ,{"ALTYN_DB":t.name+"/test.db"})
        env.start();self.addCleanup(env.stop)
        Store().seed(fixture())
        self.client=TestClient(app);self.addCleanup(self.client.close)
        self.headers={}
        accounts=Accounts()
        for role in ("admin","manager","master","instructor","worker"):
            accounts.provision(role,"test-long-password",role,"1" if role=="worker" else None)
            result=self.client.post("/api/v1/auth/login",json={"username":role,"password":"test-long-password"})
            self.assertEqual(result.status_code,200,result.text)
            self.headers[role]={"Authorization":"Bearer "+result.json()["access_token"]}
    def test_read_boundaries(self):
        paths={
            "/overview":{"admin","manager"},
            "/employees":{"admin","manager"},
            "/occupancy/actual":{"admin","manager"},
            "/audit":{"admin","manager"},
            "/me/status":{"worker"},
            "/me/bookings":{"worker"},
            "/maintenance":{"admin","manager","master"},
            "/sports/bookings?session_id=2026-12-10:1":{"admin","instructor"},
            "/sports/facilities":{"admin","manager","master","instructor","worker"}
        }
        for path,allowed in paths.items():
            self.assertEqual(self.client.get("/api/v1"+path).status_code,401,path)
            for role,h in self.headers.items():
                with self.subTest(path=path,role=role):
                    self.assertEqual(self.client.get("/api/v1"+path,headers=h).status_code,200 if role in allowed else 403)
    def test_non_admin_cannot_commit_rotation(self):
        before=Store().load()
        for role in ("manager","master","instructor","worker"):
            r=self.client.post("/api/v1/allocation/commit",headers=self.headers[role],json={"rotation_id":"2026-12-12","revision":0})
            self.assertEqual(r.status_code,403,role)
        self.assertEqual(Store().load(),before)
    def test_login_openapi_documents_rate_limit(self):
        data=self.client.get("/openapi.json").json()
        responses=data["paths"]["/api/v1/auth/login"]["post"]["responses"]
        self.assertIn("Retry-After",responses["429"]["headers"])
