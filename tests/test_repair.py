import unittest
from copy import deepcopy
from altyn import core
from test_core import fixture
from test_resolution import extra

class RepairTests(unittest.TestCase):
    def test_preview_evacuates_and_rebinds(self):
        s=fixture();extra(s)
        before=deepcopy(s)
        after,result=core.repair_preview(s,"r")
        self.assertEqual(s,before)
        self.assertTrue(result["feasible"])
        self.assertEqual(result["moves"],[{"id":"1","from_bed":"b","to_bed":"b2","kind":"employee"}])
        self.assertEqual(after["rooms"]["r"]["status"],"на ремонте")
        self.assertEqual(after["stays"]["1"]["bed_id"],"b2")
        self.assertEqual(set(after["beds"]["b2"]["reserved"]),{"1","2"})
        self.assertEqual(core.validate_state(after),[])
    def test_no_destination_leaves_source_unchanged(self):
        s=fixture();before=deepcopy(s)
        after,result=core.repair_preview(s,"r")
        self.assertFalse(result["feasible"])
        self.assertEqual(result["conflicts"][0]["reason"],"NO_EVACUATION_BED")
        self.assertEqual(s,before)
        self.assertEqual(after,before)
        self.assertIsNone(result["after"])
    def test_empty_room_reports_future_reservation_risk(self):
        s=fixture();s["stays"].clear()
        after,result=core.repair_preview(s,"r")
        self.assertTrue(result["feasible"])
        self.assertEqual(result["remaining_fixed_reservations"],[{"bed_id":"b","employees":["1","2"]}])
        self.assertEqual(after["rooms"]["r"]["status"],"на ремонте")
    def test_already_closed_rejected(self):
        s=fixture();s["rooms"]["r"]["status"]="на ремонте"
        with self.assertRaises(ValueError):core.repair_preview(s,"r")
