import unittest
from copy import deepcopy
from altyn import core


def fixture():
    p=dict(id='a',camp=core.PIONEER,sex=core.MAN,shift=core.DAY,partner='',start='2026-12-12',end='2026-12-27')
    q={**p,'id':'b','start':'2026-12-27','end':'2027-01-11'}
    room=dict(id='r',camp=core.PIONEER,building='П2',floor=1,female=False,status='работает',capacity=1)
    s=dict(date='2026-12-10',employees={},rooms={'r':room},beds={'b1':dict(id='b1',room_id='r',reserved=[])},stays={},guests={},rotations={'2026-12-12':dict(arrivals=[p],departures=[]),'2026-12-27':dict(arrivals=[q],departures=[p])},applied=[],unresolved=[])
    return s,p,q


class TemporaryAllocationTests(unittest.TestCase):
    def test_departed_unpaired_worker_does_not_block_next_arrival(self):
        s,p,q=fixture();before=deepcopy(s)
        first,errors=core.preview(s,'2026-12-12')
        self.assertEqual(errors,[])
        second,errors=core.preview(first,'2026-12-27')
        self.assertEqual(errors,[])
        self.assertEqual(second['stays']['b']['bed_id'],'b1')
        self.assertEqual(second['beds']['b1']['reserved'],[])
        self.assertEqual(core.validate_state(second),[])
        self.assertEqual(s,before)

    def test_explicit_singleton_reservation_remains_protected(self):
        s,p,q=fixture();s['employees']['a']=p;s['beds']['b1']['reserved']=['a']
        first,errors=core.preview(s,'2026-12-12');self.assertEqual(errors,[])
        second,errors=core.preview(first,'2026-12-27')
        self.assertEqual(errors[0]['reason'],'NO_FEASIBLE_BED')
        self.assertEqual(second['beds']['b1']['reserved'],['a'])

    def test_move_does_not_create_permanent_reservation(self):
        s,p,q=fixture();s['employees']['a']=p
        s['rooms']['r2']={**s['rooms']['r'],'id':'r2'}
        s['beds']['b2']=dict(id='b2',room_id='r2',reserved=[])
        core.place(s,p,'employee','b1');s['date']=p['start']
        core.move(s,'a','b2')
        self.assertEqual(s['stays']['a']['bed_id'],'b2')
        self.assertEqual(s['beds']['b2']['reserved'],[])

    def test_manual_resolution_does_not_create_permanent_reservation(self):
        s,p,q=fixture();s['rooms']['r']['status']='на ремонте'
        first,errors=core.preview(s,'2026-12-12');self.assertEqual(errors[0]['reason'],'NO_FEASIBLE_BED')
        first['rooms']['r']['status']='работает'
        core.resolve_arrival(first,'a','b1')
        self.assertEqual(first['beds']['b1']['reserved'],[])
        self.assertTrue(first['unresolved'][0]['resolved'])
