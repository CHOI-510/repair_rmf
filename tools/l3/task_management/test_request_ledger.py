from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from request_ledger import RequestLedger


class LedgerTests(unittest.TestCase):
    def setUp(self):
        self.root = TemporaryDirectory()
        self.addCleanup(self.root.cleanup)
        self.path = Path(self.root.name) / 'requests.sqlite'
        self.payload = {'type': 'robot_task_request', 'request': {'description': 'first'}}

    def test_atomic_claim_and_scope(self):
        with RequestLedger(self.path) as ledger:
            self.assertTrue(ledger.register('key', self.payload, 'fixture'))
            self.assertFalse(ledger.register('key', self.payload, 'other'))
            self.assertFalse(ledger.register('key', {**self.payload, 'robot': 'other'}, 'fixture'))

        def claim(_index):
            with RequestLedger(self.path) as ledger:
                self.assertTrue(ledger.register('key', self.payload, 'fixture'))
                return ledger.claim('key')

        with ThreadPoolExecutor(4) as pool:
            self.assertEqual(sum(pool.map(claim, range(8))), 1)
        with RequestLedger(self.path) as ledger:
            self.assertEqual(ledger.get('key')['phase'], 'submitting')
            ledger.uncertain('key', 'missing reply')
            self.assertFalse(ledger.claim('key'))

    def test_booking_and_terminal_immutability(self):
        with RequestLedger(self.path) as ledger:
            ledger.register('key', self.payload, 'fixture')
            ledger.claim('key')
            ledger.uncertain('key', 'response not observed by replay')
            booking = {'id': 'booked'}
            ledger.acknowledge('key', {'success': True, 'state': {'booking': booking}})
            ledger.observe('key', {'booking': {'id': 'other'}, 'status': 'failed'})
            self.assertEqual(ledger.get('key')['phase'], 'accepted')
            ledger.observe('key', {'booking': booking, 'status': 'underway'})
            ledger.observe('key', {'booking': booking, 'status': 'standby'})
            self.assertEqual(ledger.get('key')['phase'], 'executing')
            ledger.observe('key', {'booking': booking, 'status': 'canceled'})
            ledger.observe('key', {'booking': booking, 'status': 'completed'})
            self.assertEqual(ledger.get('key')['final_status'], 'canceled')
            self.assertFalse(ledger.claim('key'))

    def test_failed_and_rejected_remain_terminal(self):
        with RequestLedger(self.path) as ledger:
            ledger.register('reject', self.payload, 'fixture')
            ledger.claim('reject')
            ledger.acknowledge('reject', {'success': False, 'errors': ['declined']})
            self.assertEqual(ledger.get('reject')['final_status'], 'rejected')
            self.assertFalse(ledger.claim('reject'))

            ledger.register('failed', self.payload, 'fixture')
            ledger.claim('failed')
            state = {'booking': {'id': 'failed-booking'}, 'status': 'failed'}
            self.assertTrue(ledger.recover('failed', state))
            self.assertFalse(ledger.recover('failed', {'booking': {'id': 'unrelated'}}))
            self.assertEqual(ledger.get('failed')['final_status'], 'failed')
            self.assertEqual(ledger.get('failed')['booking_id'], 'failed-booking')
            self.assertFalse(ledger.claim('failed'))
