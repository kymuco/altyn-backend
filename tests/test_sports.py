import unittest
from copy import deepcopy
from altyn import core, sports
from test_core import fixture

def sports_fixture():
    s=fixture()
    s["facilities"]={"f":{"id":"f","name":"Gym","camp":core.PIONEER,"capacity":1}}
    s["schedule"]=[{"id":"1","facility_id":"f","weekday":"Чт","start":"17:00","end":"18:00","type":"Gym"},
                   {"id":"2","facility_id":"f","weekday":"Чт","start":"17:30","end":"18:30","type":"Gym"},
                   {"id":"3","facility_id":"f","weekday":"Чт","start":"21:00","end":"22:00","type":"Gym"}]
    for id in ("2","3"):
        s["employees"][id]={**s["employees"]["1"],"id":id,"partner":""}
        s["stays"][id]={**s["stays"]["1"],"id":id,"bed_id":id}
    return s

class SportTests(unittest.TestCase):
    def test_waitlist_fifo(self):
        s=sports_fixture();key="2026-12-10:1"
        a,_,_=sports.book(s,"1",key)
        b,_,_=sports.book(s,"2",key,True)
        c,_,_=sports.book(s,"3",key,True)
        self.assertEqual(sports.view(s,c)["position"],2)
        self.assertEqual(sports.session(s,key)["booked"],1)
        self.assertEqual(sports.session(s,key)["waiting"],2)
        changed,promoted=sports.cancel(s,a["id"])
        self.assertTrue(changed)
        self.assertEqual(promoted,[b["id"]])
        self.assertEqual(sports.view(s,c)["position"],1)
        self.assertEqual(sports.session(s,key)["available"],0)
    def test_offsite_and_overlap(self):
        s=sports_fixture()
        del s["stays"]["2"]
        with self.assertRaisesRegex(ValueError,"NOT_ON_SITE"): sports.book(s,"2","2026-12-10:1")
        sports.book(s,"1","2026-12-10:1")
        with self.assertRaisesRegex(ValueError,"BOOKING_OVERLAP"): sports.book(s,"1","2026-12-10:2")
    def test_optional_policies(self):
        s=sports_fixture();s["sport_policy"]={"outside_work":True,"weekly_limit":1}
        with self.assertRaisesRegex(ValueError,"WORK_SHIFT_OVERLAP"): sports.book(s,"1","2026-12-10:1")
        sports.book(s,"1","2026-12-10:3")
        s["sport_policy"]["outside_work"]=False
        with self.assertRaisesRegex(ValueError,"WEEKLY_LIMIT"): sports.book(s,"1","2026-12-10:1")
    def test_promotion_skips_ineligible_worker(self):
        s=sports_fixture();key="2026-12-10:1"
        a,_,_=sports.book(s,"1",key)
        b,_,_=sports.book(s,"2",key,True)
        c,_,_=sports.book(s,"3",key,True)
        del s["stays"]["2"]
        _,promoted=sports.cancel(s,a["id"])
        self.assertEqual(promoted,[c["id"]])
        self.assertEqual(b["status"],"cancelled")
    def test_attendance_only_confirmed(self):
        s=sports_fixture();key="2026-12-10:1"
        a,_,_=sports.book(s,"1",key)
        b,_,_=sports.book(s,"2",key,True)
        with self.assertRaisesRegex(ValueError,"NOT_CONFIRMED"): sports.attendance(s,b["id"])
        self.assertTrue(sports.attendance(s,a["id"]))
        self.assertFalse(sports.attendance(s,a["id"]))
        with self.assertRaisesRegex(ValueError,"ALREADY_ATTENDED"): sports.cancel(s,a["id"])
