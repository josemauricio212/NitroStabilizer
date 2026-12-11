import tempfile
from pathlib import Path
import unittest

from canto_power import BALANCED, SAVER, ExternalChange, FocusGate, Journal, Lease, PowerError, Record

ORIGINAL='12345678-1234-1234-1234-123456789abc'
EXTERNAL='12345678-1234-1234-1234-123456789abd'

class Fake:
    def __init__(self):
        self.current=ORIGINAL
        self.plans={ORIGINAL,BALANCED,SAVER}
        self.calls=[]
    def active(self): return self.current
    def available(self): return self.plans.copy()
    def activate(self,target):
        self.current=target
        self.calls.append(target)


class PlanTests(unittest.TestCase):
    def setUp(self):
        temp=tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.backend=Fake()
        self.journal=Journal(Path(temp.name)/'state.json')
        self.lease=Lease(self.backend,self.journal)

    def test_apply_and_restore(self):
        self.assertTrue(self.lease.apply(BALANCED))
        self.assertEqual(self.journal.read(),Record(ORIGINAL,BALANCED))
        self.assertTrue(self.lease.restore())
        self.assertEqual(self.backend.calls,[BALANCED,ORIGINAL])
        self.assertIsNone(self.journal.read())

    def test_followup_uses_original_not_previous_profile(self):
        self.lease.apply(BALANCED)
        self.lease.apply(SAVER)
        self.lease.restore()
        self.assertEqual(self.backend.calls,[BALANCED,ORIGINAL,SAVER,ORIGINAL])

    def test_respect_external_change(self):
        self.lease.apply(BALANCED)
        self.backend.current=EXTERNAL
        with self.assertRaises(ExternalChange):
            self.lease.check()
        self.assertFalse(self.lease.restore())
        self.assertEqual(self.backend.calls,[BALANCED])
        self.assertEqual(self.backend.active(),EXTERNAL)

    def test_crash_recovery(self):
        self.lease.apply(SAVER)
        self.assertTrue(Lease(self.backend,self.journal).restore())
        self.assertEqual(self.backend.active(),ORIGINAL)

    def test_crash_recovery_respects_external_change(self):
        self.lease.apply(SAVER)
        self.backend.current=EXTERNAL
        self.assertFalse(Lease(self.backend,self.journal).restore())
        self.assertEqual(self.backend.active(),EXTERNAL)

    def test_missing_or_unapproved_target_leaves_state_alone(self):
        self.backend.plans.remove(SAVER)
        for target in (SAVER,EXTERNAL):
            with self.assertRaises(PowerError):
                self.lease.apply(target)
        self.assertEqual(self.backend.calls,[])
        self.assertIsNone(self.journal.read())

    def test_existing_plan_no_write(self):
        self.backend.current=BALANCED
        self.assertFalse(self.lease.apply(BALANCED))
        self.assertFalse(self.lease.restore())
        self.assertEqual(self.backend.calls,[])

    def test_failure_after_plan_changed_rolls_back(self):
        call=self.backend.activate
        def activate(plan):
            call(plan)
            if plan==SAVER: raise PowerError('falha após troca')
        self.backend.activate=activate
        with self.assertRaises(PowerError):
            self.lease.apply(SAVER)
        self.assertEqual(self.backend.calls,[SAVER,ORIGINAL])
        self.assertIsNone(self.journal.read())

    def test_bad_journal_cannot_apply(self):
        self.journal.path.write_text('{"original":"bad","applied":"bad"}',encoding='utf-8')
        with self.assertRaises(PowerError):
            self.lease.apply(BALANCED)
        self.assertEqual(self.backend.calls,[])


class GateTests(unittest.TestCase):
    def test_waits_for_stable_focus_and_alt_tab(self):
        gate=FocusGate()
        self.assertIsNone(gate.update(True,True,0))
        self.assertIsNone(gate.update(False,True,2))
        self.assertIsNone(gate.update(True,True,3))
        self.assertIsNone(gate.update(True,True,6))
        self.assertIs(gate.update(True,True,7),True)
        self.assertIsNone(gate.update(False,True,8))
        self.assertIsNone(gate.update(True,True,10))
        self.assertIsNone(gate.update(False,True,11))
        self.assertIs(gate.update(False,True,17),False)

    def test_unplug_restores_without_waiting(self):
        gate=FocusGate()
        self.assertIsNone(gate.update(True,False,0))
        self.assertIsNone(gate.update(True,False,7))
        self.assertIsNone(gate.update(True,True,8))
        self.assertIs(gate.update(True,True,12),True)
        self.assertIs(gate.update(True,False,13),False)

if __name__=='__main__':
    unittest.main()
