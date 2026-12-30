"""Smoke tests for rc1_adapter_skeleton. Stdlib unittest only.

Run: python3 -m unittest test_rc1_adapter_skeleton -v
These tests validate the SKELETON's fail-closed/provenance behaviour only.
They are not candidate evidence and must never be reported as RC1 PASS.
"""
import unittest

from rc1_adapter_skeleton import (
    IntakeEvidence,
    Origin,
    Rc1AdapterSkeleton,
    evaluate_intake,
)


def full_intake() -> IntakeEvidence:
    return IntakeEvidence(
        checkpoint_id="test-checkpoint",
        artifact_name="EXAMPLE_RC1.zip",
        artifact_sha256="0" * 64,
        artifact_crc_ok=True,
        manifest_present=True,
        manifest_match=True,
        manifest_extra_missing=0,
        source_diff_reviewed=True,
        harness_35_cases_run=True,
        harness_35_cases_passed=35,
        lut_integrity_ok=True,
        staging_54_164_reconciled=True,
        windows_locking_checked=True,
        ram_time_measured=True,
        live_jpeg_sync_checked=True,
        id11_13_checked=True,
        recovery_id18_checked=True,
        pending_ids_reconciled={"ID03": True, "ID14": True, "ID15": True},
    )


class FakeBackend:
    """Trivial delegate target for skeleton tests (not a product engine)."""

    def create_session(self, expected_metadata):
        return {"ok": True, "session_id": "s1"}

    def get_state(self, session_id):
        return {"ok": False, "error_code": "UNKNOWN_SESSION", "message": "x"}


class TestIntake(unittest.TestCase):
    def test_empty_intake_is_blocked(self):
        v = evaluate_intake(IntakeEvidence())
        self.assertEqual(v["verdict"], "BLOCKED")
        self.assertTrue(v["blockers"])
        self.assertEqual(v["pending_reconciliation"], ["ID03", "ID14", "ID15"])
        self.assertEqual(v["pending_status"], "PENDING RECONCILIATION")

    def test_full_intake_ready(self):
        v = evaluate_intake(full_intake())
        self.assertEqual(v["verdict"], "READY_FOR_CANDIDATE_QA")
        self.assertEqual(v["blockers"], [])
        self.assertEqual(v["pending_status"], "RECONCILED")

    def test_one_missing_gate_blocks(self):
        ev = full_intake()
        ev.windows_locking_checked = None
        v = evaluate_intake(ev)
        self.assertEqual(v["verdict"], "BLOCKED")
        self.assertTrue(any("windows_locking" in b for b in v["blockers"]))

    def test_manifest_extra_missing_must_be_zero(self):
        ev = full_intake()
        ev.manifest_extra_missing = 3
        self.assertEqual(evaluate_intake(ev)["verdict"], "BLOCKED")


class TestProvenanceGate(unittest.TestCase):
    def test_mock_origin_refuses_candidate_work(self):
        a = Rc1AdapterSkeleton(Origin.MOCK, backend=FakeBackend(),
                               candidate_id="should-be-dropped",
                               intake=full_intake())
        self.assertIsNone(a.candidate_id)
        r = a.create_session({})
        self.assertFalse(r["ok"])
        self.assertEqual(r["error_code"], "NOT_A_CANDIDATE")
        self.assertEqual(r["origin"], "mock")

    def test_each_non_candidate_origin_refused(self):
        for origin in Origin:
            if origin.is_candidate:
                continue
            a = Rc1AdapterSkeleton(origin, backend=FakeBackend(),
                                   intake=full_intake())
            self.assertEqual(a.create_session({})["error_code"],
                             "NOT_A_CANDIDATE", origin)

    def test_candidate_without_intake_blocked(self):
        a = Rc1AdapterSkeleton(Origin.REAL_CANDIDATE, backend=FakeBackend(),
                               candidate_id="rc1-x")
        r = a.create_session({})
        self.assertEqual(r["error_code"], "INTAKE_BLOCKED")
        self.assertTrue(r["blockers"])

    def test_candidate_without_backend_not_connected(self):
        a = Rc1AdapterSkeleton(Origin.REAL_CANDIDATE, backend=None,
                               candidate_id="rc1-x", intake=full_intake())
        r = a.create_session({})
        self.assertEqual(r["error_code"], "CANDIDATE_NOT_CONNECTED")

    def test_candidate_delegates_and_tags(self):
        a = Rc1AdapterSkeleton(Origin.REAL_CANDIDATE, backend=FakeBackend(),
                               candidate_id="rc1-x", intake=full_intake())
        r = a.create_session({"camera_model": "ILCE-7C"})
        self.assertTrue(r["ok"])
        self.assertEqual(r["origin"], "real_candidate")
        self.assertEqual(r["candidate_id"], "rc1-x")
        # Backend failures pass through unchanged (plus provenance).
        r2 = a.get_state("nope")
        self.assertFalse(r2["ok"])
        self.assertEqual(r2["error_code"], "UNKNOWN_SESSION")

    def test_hello_reports_pending_ids(self):
        a = Rc1AdapterSkeleton(Origin.REAL_CANDIDATE)
        h = a.hello()
        self.assertEqual(h["intake_verdict"], "BLOCKED")
        self.assertEqual(h["pending_reconciliation"],
                         ["ID03", "ID14", "ID15"])
        self.assertFalse(h["backend_connected"])


if __name__ == "__main__":
    unittest.main()
