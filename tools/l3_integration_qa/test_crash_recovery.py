import multiprocessing
import os
from pathlib import Path
import sys
import tempfile
import unittest

LEDGER_DIR = Path(__file__).resolve().parents[1] / "l3" / "task_management"
sys.path.insert(0, str(LEDGER_DIR))

from request_ledger import RequestLedger

PAYLOAD = {"type": "robot_task_request", "request": {"description": "same-work"}}
REQUEST_ID = "request-1"
SCOPE = "fake:153:qa"
BOOKING = "booking-1"


def _crash_worker(path, point):
    if point == "before_register":
        os._exit(86)

    with RequestLedger(path) as ledger:
        ledger.register(REQUEST_ID, PAYLOAD, SCOPE)
        if point == "after_register":
            os._exit(86)

        ledger.claim(REQUEST_ID)
        if point in {
            "after_claim",
            "after_publish_before_reply",
            "before_booking_saved",
        }:
            os._exit(86)

        ledger.acknowledge(
            REQUEST_ID,
            {"success": True, "state": {"booking": {"id": BOOKING}}},
        )
        if point == "after_booking_saved":
            os._exit(86)

        if point in {"task_in_progress", "before_terminal_saved"}:
            ledger.observe(
                REQUEST_ID,
                {"booking": {"id": BOOKING}, "status": "underway"},
            )
            os._exit(86)

        if point == "after_terminal_saved":
            ledger.observe(
                REQUEST_ID,
                {"booking": {"id": BOOKING}, "status": "completed"},
            )
            os._exit(86)


def _claim_worker(path, results):
    with RequestLedger(path) as ledger:
        ledger.register(REQUEST_ID, PAYLOAD, SCOPE)
        results.put(ledger.claim(REQUEST_ID))


class LedgerCrashRecoveryTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.path = str(Path(self.temp.name) / "requests.sqlite")

    def test_request_key_replay_preserves_wire_id_and_single_claim(self):
        with RequestLedger(self.path) as ledger:
            self.assertTrue(ledger.register(REQUEST_ID, PAYLOAD, SCOPE))
            first = ledger.get(REQUEST_ID)["wire_request_id"]
            self.assertTrue(ledger.claim(REQUEST_ID))

        with RequestLedger(self.path) as ledger:
            self.assertTrue(ledger.register(REQUEST_ID, PAYLOAD, SCOPE))
            self.assertEqual(ledger.get(REQUEST_ID)["wire_request_id"], first)
            self.assertFalse(ledger.claim(REQUEST_ID))

    def test_same_payload_with_different_keys_is_not_deduplicated(self):
        with RequestLedger(self.path) as ledger:
            self.assertTrue(ledger.register("request-a", PAYLOAD, SCOPE))
            self.assertTrue(ledger.register("request-b", PAYLOAD, SCOPE))
            self.assertTrue(ledger.claim("request-a"))
            self.assertTrue(ledger.claim("request-b"))

    def test_process_crash_windows_reopen_with_expected_durable_phase(self):
        expected = {
            "before_register": None,
            "after_register": ("new", None),
            "after_claim": ("submitting", None),
            "after_publish_before_reply": ("submitting", None),
            "before_booking_saved": ("submitting", None),
            "after_booking_saved": ("accepted", BOOKING),
            "task_in_progress": ("executing", BOOKING),
            "before_terminal_saved": ("executing", BOOKING),
            "after_terminal_saved": ("terminal", BOOKING),
        }
        for point, expected_row in expected.items():
            with self.subTest(point=point):
                path = str(Path(self.temp.name) / f"{point}.sqlite")
                process = multiprocessing.get_context("fork").Process(
                    target=_crash_worker,
                    args=(path, point),
                )
                process.start()
                process.join(timeout=10)
                self.assertFalse(process.is_alive(), f"crash fixture hung at {point}")
                self.assertEqual(process.exitcode, 86, f"crash fixture missed {point}")
                if expected_row is None:
                    self.assertFalse(Path(path).exists())
                    continue
                phase, booking_id = expected_row
                with RequestLedger(path) as ledger:
                    row = ledger.get(REQUEST_ID)
                    self.assertEqual(row["phase"], phase)
                    self.assertEqual(row["booking_id"], booking_id)
                    if phase in {"submitting", "uncertain", "accepted", "executing", "terminal"}:
                        self.assertFalse(ledger.claim(REQUEST_ID))
                    if phase == "terminal":
                        self.assertEqual(row["final_status"], "completed")

    def test_atomic_claim_across_independent_processes(self):
        results = multiprocessing.get_context("fork").Queue()
        processes = [
            multiprocessing.get_context("fork").Process(
                target=_claim_worker,
                args=(self.path, results),
            )
            for _ in range(8)
        ]
        for process in processes:
            process.start()
        for process in processes:
            process.join(timeout=10)
            self.assertFalse(process.is_alive())
            self.assertEqual(process.exitcode, 0)
        self.assertEqual(sum(results.get(timeout=2) for _ in processes), 1)


if __name__ == "__main__":
    unittest.main()
