import unittest
from copy import deepcopy
from altyn import core

class CapacityDiagnosticsTests(unittest.TestCase):
    def test_free_reserved_bed_is_not_available(self):
        p=dict(id='new',camp=core.PIONEER,sex=core.MAN,shift=core.DAY,partner='',start='2026-12-12',end='2026-12-27')
        other={**p,'id':'other'}
        night={**p,'id':'night','shift':core.NIGHT}
        resident={**p,'id':'resident'}
        room=dict(id='r',camp=core.PIONEER,building='П2',floor=1,female=False,status='работает',capacity=1)
        s=dict(employees={x['id']:x for x in (p,other,night,resident)}, guests={},
               rooms={'r':room,'n':{**room,'id':'n','capacity':2},'o':{**room,'id':'o'},'g':{**room,'id':'g','building':'П4'},'h':{**room,'id':'h','camp':core.HIGH,'building':'Л1'}},
               beds={'r1':dict(id='r1',room_id='r',reserved=['other']),
                     'n1':dict(id='n1',room_id='n',reserved=['night']),
                     'n2':dict(id='n2',room_id='n',reserved=[]),
                     'o1':dict(id='o1',room_id='o',reserved=['resident']),
                     'g1':dict(id='g1',room_id='g',reserved=[]),
                     'h1':dict(id='h1',room_id='h',reserved=[])},
               stays={'resident':dict(id='resident',bed_id='o1',kind='employee',start='2026-12-01',end='2026-12-16')})
        before=deepcopy(s)
        failure=core.assign(s,p,'employee')
        self.assertEqual(failure['reason'],'NO_FEASIBLE_BED')
        self.assertEqual(failure.get('capacity'),{'free_in_eligible_zone':3,'free_reserved_for_others':2,'free_shift_conflict':2,'free_eligible_now':0})
        self.assertEqual(s,before)

    def test_partner_conflict_also_contains_capacity_diagnostics(self):
        p=dict(id='a',camp=core.PIONEER,sex=core.MAN,shift=core.DAY,partner='b',start='2026-12-12',end='2026-12-27')
        q={**p,'id':'b','partner':'a'}
        s=dict(employees={'a':p,'b':q},guests={},rooms={'r':dict(id='r',camp=core.PIONEER,building='П2',floor=1,female=False,status='работает',capacity=1)},beds={'b1':dict(id='b1',room_id='r',reserved=['a','b'])},stays={'b':dict(id='b',bed_id='b1',kind='employee',start='2026-12-01',end='2026-12-16')})
        failure=core.assign(s,p,'employee')
        self.assertEqual(failure['blocked_by'],'PARTNER_OCCUPIED')
        self.assertEqual(failure.get('capacity'),{'free_in_eligible_zone':0,'free_reserved_for_others':0,'free_shift_conflict':0,'free_eligible_now':0})
