import tempfile
import unittest
from pathlib import Path
from altyn import core
from altyn.acceptance import run
from altyn.store import Store
from make_case_fixture import make_archive

class ArchiveIntegrationTests(unittest.TestCase):
    def test_import_rotate_persist_reopen(self):
        with tempfile.TemporaryDirectory() as t:
            path=Path(t)/"case.zip";make_archive(path)
            state=core.import_archive(path.read_bytes())
            db=Path(t)/"camp.db"
            Store(db).seed(state)
            self.assertEqual(Store(db).load(),(0,state))
            for i,on in enumerate(sorted(state["rotations"]),1):
                st=Store(db)
                rev,current=st.load()
                planned,conflicts=core.preview(current,on)
                self.assertEqual(conflicts,[])
                self.assertEqual(core.validate_state(planned),[])
                self.assertEqual(st.load(),(rev,current))
                with st.edit(rev) as s:
                    s.clear();s.update(planned)
                self.assertEqual(Store(db).load(),(i,planned))
                self.assertIn("GUEST1",planned["stays"]) if i==1 else self.assertNotIn("GUEST1",planned["stays"])
            report=run(path)
            self.assertTrue(report["passed"])
            self.assertEqual(report["rotations"],2)
            self.assertEqual(report["conflict_total"],0)
