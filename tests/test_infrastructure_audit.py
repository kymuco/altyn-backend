import asyncio
import tempfile
import threading
import unittest
from contextlib import closing
from unittest.mock import patch
import httpx
from fastapi.testclient import TestClient
from altyn import core
from altyn.auth import Accounts
from altyn.main import app
from altyn.store import Store
from test_core import fixture

class InfrastructureAuditTests(unittest.TestCase):
    def setUp(self):
        t=tempfile.TemporaryDirectory();self.addCleanup(t.cleanup)
        self.path=t.name+"/test.db"
        env=patch.dict("os.environ",{"ALTYN_DB":self.path})
        env.start();self.addCleanup(env.stop)
        Store().seed(fixture())
        acc=Accounts();acc.provision("admin","test-admin-password","admin")
        self.token=acc.login("admin","test-admin-password")["access_token"]
        self.h={"Authorization":"Bearer "+self.token}

    def test_oversized_http_body_rejected(self):
        with TestClient(app) as c:
            r=c.post("/api/v1/auth/login",content=b"x"*1_000_001,headers={"Content-Type":"application/json"})
            self.assertEqual(r.status_code,413)

    def test_chunked_request_cannot_bypass_body_limit(self):
        async def run():
            async def chunks():
                for _ in range(11): yield b"x"*100_000
            async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app),base_url="http://test") as c:
                r=await c.post("/api/v1/auth/login",content=chunks(),headers={"Content-Type":"application/json"})
                self.assertEqual(r.status_code,413)
        asyncio.run(run())

    def test_validation_error_does_not_echo_password(self):
        password="private-sentinel-"*30
        with TestClient(app) as c:
            r=c.post("/api/v1/auth/login",json={"username":"admin","password":password})
            self.assertEqual(r.status_code,422)
            self.assertNotIn("private-sentinel",r.text)

    def test_read_only_access_during_write_transaction(self):
        connect=Store.connect
        def fast_connect(self):
            db=connect(self);db.execute("PRAGMA busy_timeout=30");return db
        st=Store()
        with closing(st.connect()) as writer:
            writer.execute("BEGIN IMMEDIATE")
            with patch.object(Store,"connect",fast_connect):
                self.assertEqual(Store().load()[0],0)
                self.assertEqual(Accounts(Store()).identify(self.token)["role"],"admin")
            writer.rollback()

    def test_workbook_parse_does_not_block_event_loop(self):
        started=threading.Event();released=threading.Event();finished=threading.Event()
        def slow_parse(raw):
            started.set()
            released.wait(2)
            finished.set()
            raise ValueError("invalid workbook")
        async def run():
            async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app),base_url="http://test") as c:
                task=asyncio.create_task(c.post("/api/v1/rotations/import",headers=self.h,files={"file":("bad.xlsx",b"bad")}))
                try:
                    async def wait_started():
                        while not started.is_set():
                            if task.done(): self.fail("upload did not reach parser")
                            await asyncio.sleep(0.005)
                    await asyncio.wait_for(wait_started(),5)
                    self.assertEqual((await c.get("/health")).status_code,200)
                    self.assertFalse(finished.is_set(),"workbook parser blocked the event loop")
                finally:
                    released.set()
                    self.assertEqual((await task).status_code,422)
        with patch.object(core,"rotation",slow_parse): asyncio.run(run())
