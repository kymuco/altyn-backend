import unittest
from copy import deepcopy
from altyn import core
from test_core import fixture

class CalendarTests(unittest.TestCase):
    def test_guest_between_rotations(self):
        s=fixture()
        s["rooms"]["g"]=dict(id="g",camp=core.PIONEER,building="П4",floor=1,female=False,status="работает",capacity=1)
        s["beds"]["gb"]=dict(id="gb",room_id="g",reserved=[])
        s["guests"]["g1"]=dict(id="g1",camp=core.PIONEER,sex="М",start="2026-12-11",end="2026-12-12")
        before=deepcopy(s)
        after,timeline=core.advance(s,"2026-12-12")
        self.assertEqual(s,before)
        self.assertEqual(timeline[0]["camps"][0]["occupied"],2)
        self.assertEqual(timeline[1]["camps"][0]["occupied"],1)
        self.assertNotIn("g1",after["stays"])
        self.assertEqual(core.validate_state(after),[])
    def test_guest_deficit_reported_on_calendar_day(self):
        s=fixture()
        s["guests"]["g1"]=dict(id="g1",camp=core.PIONEER,sex="М",start="2026-12-11",end="2026-12-12")
        after,errors=core.preview(s,"2026-12-12")
        self.assertEqual(errors[0]["date"],"2026-12-11")
        self.assertEqual(errors[0]["reason"],"NO_FEASIBLE_BED")
        self.assertNotIn("g1",after["stays"])
    def test_move_rebinds_pair(self):
        s=fixture()
        s["rooms"]["r2"]={**s["rooms"]["r"],"id":"r2"}
        s["beds"]["b2"]=dict(id="b2",room_id="r2",reserved=[])
        core.move(s,"1","b2")
        self.assertEqual(s["beds"]["b"]["reserved"],[])
        self.assertEqual(s["beds"]["b2"]["reserved"],["1","2"])
        self.assertEqual(core.validate_state(s),[])
        after,errors=core.preview(s,"2026-12-12")
        self.assertEqual(errors,[])
        self.assertEqual(after["stays"]["2"]["bed_id"],"b2")
    def test_move_rejects_repair_without_mutation(self):
        s=fixture()
        s["rooms"]["r2"]={**s["rooms"]["r"],"id":"r2","status":"на ремонте"}
        s["beds"]["b2"]=dict(id="b2",room_id="r2",reserved=[])
        before=deepcopy(s)
        with self.assertRaises(ValueError): core.move(s,"1","b2")
        self.assertEqual(s,before)
    def test_validator_detects_double_bed(self):
        s=fixture()
        s["stays"]["2"]={**s["stays"]["1"],"id":"2"}
        self.assertIn("DOUBLE_OCCUPANCY",[x["reason"] for x in core.validate_state(s)])
