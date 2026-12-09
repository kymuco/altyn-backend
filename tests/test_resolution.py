import unittest
from copy import deepcopy
from altyn import core
from test_core import fixture

def extra(s,status="работает",camp=core.PIONEER):
    s["rooms"]["r2"]={**s["rooms"]["r"],"id":"r2","status":status,"camp":camp}
    s["beds"]["b2"]=dict(id="b2",room_id="r2",reserved=[])

class ResolutionTests(unittest.TestCase):
    def test_fixed_pair_reassigned_if_bed_unavailable(self):
        s=fixture(); extra(s)
        s["rooms"]["r"]["status"]="на ремонте"
        before=deepcopy(s)
        after,errors=core.preview(s,"2026-12-12")
        self.assertEqual(errors,[])
        self.assertEqual(after["stays"]["2"]["bed_id"],"b2")
        self.assertEqual(set(after["beds"]["b2"]["reserved"]),{"1","2"})
        self.assertEqual(after["beds"]["b"]["reserved"],[])
        self.assertEqual(core.validate_state(after),[])
        self.assertEqual(s,before)
    def test_occupied_partner_blocks_alternative(self):
        s=fixture(); extra(s)
        s["rotations"]["2026-12-12"]["departures"]=[]
        after,errors=core.preview(s,"2026-12-12")
        self.assertEqual(errors[0]["blocked_by"],"PARTNER_OCCUPIED")
        self.assertNotIn("2",after["stays"])
        self.assertEqual(after["stays"]["1"]["bed_id"],"b")
    def test_manual_resolution_validates_and_keeps_history(self):
        s=fixture()
        s["rooms"]["r"]["status"]="на ремонте"
        after,errors=core.preview(s,"2026-12-12")
        self.assertEqual(errors[0]["reason"],"NO_FEASIBLE_BED")
        extra(after)
        self.assertEqual(core.resolution_options(after,"2")["beds"],["b2"])
        before=deepcopy(after)
        with self.assertRaises(ValueError): core.resolve_arrival(after,"2","b")
        self.assertEqual(after,before)
        core.resolve_arrival(after,"2","b2")
        self.assertTrue(after["unresolved"][0]["resolved"])
        self.assertEqual(core.validate_state(after),[])
        with self.assertRaises(ValueError): core.resolve_arrival(after,"2","b2")
    def test_expired_arrival_cannot_be_resolved(self):
        s=fixture();s["rooms"]["r"]["status"]="на ремонте"
        after,_=core.preview(s,"2026-12-12")
        after["date"]="2026-12-27";extra(after)
        with self.assertRaises(ValueError): core.resolve_arrival(after,"2","b2")
    def test_wrong_camp_is_not_alternative(self):
        s=fixture();extra(s,camp=core.HIGH)
        s["rooms"]["r"]["status"]="на ремонте"
        after,errors=core.preview(s,"2026-12-12")
        self.assertEqual(errors[0]["reason"],"NO_FEASIBLE_BED")
        self.assertNotIn("2",after["stays"])
