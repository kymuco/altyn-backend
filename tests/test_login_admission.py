import os
import tempfile
import time
import unittest
from concurrent.futures import ThreadPoolExecutor
from unittest.mock import patch
from fastapi.testclient import TestClient
from altyn.auth import Accounts
from altyn.main import app
from altyn.store import Store
from test_core import fixture

class LoginAdmissionTests(unittest.TestCase):
    def setUp(self):
        t=tempfile.TemporaryDirectory(); self.addCleanup(t.cleanup)
        env=patch.dict(os.environ,{"ALTYN_DB":t.name+"/test.db"})
        env.start();self.addCleanup(env.stop)
        Store().seed(fixture())
        self.accounts=Accounts()
        for name,role in (("admin","admin"),("manager","manager")):
            self.accounts.provision(name,"test-long-password",role)
        self.client=TestClient(app);self.addCleanup(self.client.close)
    def login(self,name="admin",password="wrong-password"):
        return self.client.post("/api/v1/auth/login",json={"username":name,"password":password})
    def test_limit_survives_new_client_and_reopens_after_window(self):
        for _ in range(5): self.assertEqual(self.login().status_code,401)
        with TestClient(app) as c:
            r=c.post("/api/v1/auth/login",json={"username":"admin","password":"test-long-password"})
        self.assertEqual(r.status_code,429)
        self.assertGreaterEqual(int(r.headers["Retry-After"]),1)
        self.assertLessEqual(int(r.headers["Retry-After"]),60)
        self.assertEqual(self.login("manager","test-long-password").status_code,200)
        future=time.time()+61
        with patch("altyn.auth.time.time",return_value=future):
            self.assertEqual(self.login("admin","test-long-password").status_code,200)
    def test_parallel_requests_cannot_bypass_account_limit(self):
        def attempt(_):
            with TestClient(app) as c:
                return c.post("/api/v1/auth/login",json={"username":"unknown","password":"wrong-password"}).status_code
        with ThreadPoolExecutor(max_workers=7) as pool:
            self.assertEqual(sorted(pool.map(attempt,range(7))),[401]*5+[429]*2)
    def test_peer_limit_across_names_and_spoofed_forwarding_headers(self):
        for i in range(30):
            r=self.client.post("/api/v1/auth/login",json={"username":"unknown-"+str(i),"password":"wrong-password"},headers={"X-Forwarded-For":"192.0.2."+str(i+1)})
            self.assertEqual(r.status_code,401)
        self.assertEqual(self.login("manager","test-long-password").status_code,429)
