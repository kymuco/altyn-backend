import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from fastapi.testclient import TestClient
from altyn.auth import Accounts
from altyn.backup import backup
from altyn.main import app
from altyn.store import Store
from test_core import fixture

class OperationsTests(unittest.TestCase):
    def setUp(self):
        t=tempfile.TemporaryDirectory();self.addCleanup(t.cleanup)
        self.root=Path(t.name);self.db=self.root/"state.db"
        env=patch.dict(os.environ,{"ALTYN_DB":str(self.db)})
        env.start();self.addCleanup(env.stop)
        Store().seed(fixture())
        self.accounts=Accounts()
        for name,role in (("admin","admin"),("master1","master"),("master2","master")):
            self.accounts.provision(name,"test-long-password",role)
        self.c=TestClient(app);self.addCleanup(self.c.close)
    def headers(self,name):
        return {"Authorization":"Bearer "+self.accounts.login(name,"test-long-password")["access_token"]}
    def test_master_scope_and_assignment(self):
        a=self.headers("admin");m1=self.headers("master1");m2=self.headers("master2")
        base="/api/v1/maintenance"
        created=self.c.post(base,headers=a,json={"room_id":"r","description":"Broken light"})
        self.assertEqual(created.status_code,201,created.text)
        id=created.json()["id"]
        self.assertEqual(self.c.get(base,headers=m1).json(),[])
        self.assertEqual(self.c.put(base+"/"+id+"/assignee",headers=a,json={"assignee":"unknown"}).status_code,409)
        self.assertEqual(self.c.put(base+"/"+id+"/assignee",headers=a,json={"assignee":"master1"}).status_code,200)
        self.assertEqual(len(self.c.get(base,headers=m1).json()),1)
        self.assertEqual(self.c.get(base,headers=m2).json(),[])
        self.assertEqual(self.c.patch(base+"/"+id,headers=m2,json={"status":"closed"}).status_code,403)
        self.assertEqual(self.c.patch(base+"/"+id,headers=m1,json={"status":"in_progress"}).status_code,200)
        self.assertEqual(self.c.patch(base+"/"+id,headers=m1,json={"status":"closed"}).status_code,200)
        self.assertEqual(self.c.put(base+"/"+id+"/assignee",headers=a,json={"assignee":"master2"}).status_code,409)
    def test_backup_includes_state_and_accounts_no_overwrite(self):
        dst=self.root/"copy.db"
        with Store().edit() as s: s["date"]="2026-12-11"
        backup(self.db,dst)
        self.assertEqual(Store(str(dst)).load(),Store().load())
        self.assertIsNotNone(Accounts(Store(str(dst))).login("admin","test-long-password"))
        before=dst.read_bytes()
        with self.assertRaises(FileExistsError):backup(self.db,dst)
        self.assertEqual(dst.read_bytes(),before)
