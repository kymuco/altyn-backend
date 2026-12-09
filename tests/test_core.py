import unittest
import tempfile
from pathlib import Path
from altyn import core
from altyn.store import Store

def fixture():
    p=dict(id="1",name="Example",sex="М",shift=core.DAY,camp=core.PIONEER,partner="2")
    q={**p,"id":"2","partner":"1"}
    return dict(date="2026-12-10",employees={"1":p,"2":q},rooms={"r":dict(id="r",camp=core.PIONEER,building="П2",floor=1,female=False,status="работает",capacity=1)},beds={"b":dict(id="b",room_id="r",reserved=["1","2"])},stays={"1":dict(id="1",bed_id="b",kind="employee",start="2026-11-27",end="2026-12-12")},guests={},rotations={"2026-12-12":dict(date="2026-12-12",departures=[p],arrivals=[{**q,"start":"2026-12-12","end":"2026-12-27"}])},applied=[],unresolved=[],history=[],bookings={},maintenance={},facilities={},schedule=[])

class CoreTests(unittest.TestCase):
    def test_rotation_is_pure_and_reuses_bed(self):
        s=fixture()
        result,errors=core.preview(s,"2026-12-12")
        self.assertEqual(errors,[])
        self.assertEqual(result["stays"]["2"]["bed_id"],"b")
        self.assertIn("1",s["stays"])
    def test_occupied_partner_conflict(self):
        s=fixture()
        s["rotations"]["2026-12-12"]["departures"]=[]
        result,errors=core.preview(s,"2026-12-12")
        self.assertNotIn("2",result["stays"])
        self.assertEqual(errors[0]["reason"],"NO_FEASIBLE_BED")
    def test_repair_exclusion(self):
        s=fixture()
        s["rooms"]["r"]["status"]="на ремонте"
        result,errors=core.preview(s,"2026-12-12")
        self.assertFalse(result["stays"])
        self.assertIn("ROOM_REPAIR",errors[0]["rejected"])
    def test_storage_transaction(self):
        with tempfile.TemporaryDirectory() as t:
            st=Store(str(Path(t)/"test.db"));st.seed(fixture())
            with st.edit(0) as s: s["date"]="2026-12-11"
            self.assertEqual(st.load()[0],1)
            with self.assertRaises(ValueError):
                with st.edit(0): pass
            with self.assertRaises(RuntimeError):
                with st.edit(1) as s:
                    s["date"]="bad"
                    raise RuntimeError()
            self.assertEqual(st.load()[1]["date"],"2026-12-11")
