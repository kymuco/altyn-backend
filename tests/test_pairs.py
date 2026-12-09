import unittest
from copy import deepcopy
from altyn import pairs, core, residence
from test_core import fixture

class PartnerTests(unittest.TestCase):
    def test_unlink_and_relink_keeps_resident(self):
        s=fixture();pairs.unlink(s,"1")
        self.assertEqual(s["beds"]["b"]["reserved"],["1"])
        self.assertEqual(s["employees"]["2"]["partner"],"")
        pairs.link(s,"1","2")
        self.assertEqual(s["beds"]["b"]["reserved"],["1","2"])
        self.assertEqual(s["employees"]["2"]["partner"],"1")
        self.assertEqual(core.validate_state(s),[])
    def test_incompatible_partner_no_mutation(self):
        s=fixture();pairs.unlink(s,"1");s["employees"]["2"]["shift"]=core.NIGHT
        before=deepcopy(s)
        with self.assertRaisesRegex(ValueError,"PARTNER_PROFILE_CONFLICT"):pairs.link(s,"1","2")
        self.assertEqual(s,before)
    def test_pending_physical_checkout_blocks_unlink(self):
        s=fixture();residence.initialize(s)
        s["stays"].clear()
        before=deepcopy(s)
        with self.assertRaisesRegex(ValueError,"PHYSICAL_ASSIGNMENT_PENDING"):pairs.unlink(s,"1")
        self.assertEqual(s,before)
    def test_unoccupied_pair_without_reservation(self):
        s=fixture();s["stays"].clear();pairs.unlink(s,"1")
        pairs.link(s,"1","2")
        self.assertEqual(s["beds"]["b"]["reserved"],[])
        self.assertEqual(core.validate_state(s),[])
