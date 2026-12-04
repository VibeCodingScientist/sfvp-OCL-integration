"""Check the adapter boundary without starting the study or an EVM."""

import unittest
from unittest.mock import Mock

from adapter import BINDINGS, classify_references, digest, intent, run_destination, verified_parent


class AdapterTests(unittest.TestCase):
    def setUp(self):
        binding = {key: key for key in BINDINGS}
        report = {"status": "VERIFIED_PARENT", **binding}
        self.first = report
        self.second = {**report, "authoritative": {"status": 4, "compliant": True, "settlementCount": 1}}
        self.parent = verified_parent(self.first, self.second)
        self.lab = {"account": "lab", "recorder": "recorder"}
        file_digest = digest("analysis")
        domain = {"verifyingContract": "destination"}
        terms = {
            "parentDigest": binding["parentDigest"], "sourceCheckpointDigest": binding["checkpointDigest"],
            "previousEvidenceHash": binding["parentEvidenceHash"], "parentPolicyHash": binding["parentPolicyHash"],
        }
        self.stop = intent(self.parent, file_digest, None, domain, "STOP", 1)
        self.continuation = intent(self.parent, file_digest, terms, domain, "CONTINUE", 2)

    def log(self, candidate):
        return {"account": self.lab["account"], "emitter": self.lab["recorder"],
                "intent": digest(candidate), "decision": candidate["decision"], "nonce": candidate["nonce"]}

    def test_stop_never_dispatches(self):
        dispatch = Mock()
        self.assertIsNone(run_destination(self.stop, self.log(self.stop), self.lab, dispatch))
        dispatch.assert_not_called()

    def test_continue_dispatches_once(self):
        dispatch = Mock(return_value="settled")
        self.assertEqual(run_destination(self.continuation, self.log(self.continuation), self.lab, dispatch),
                         "settled")
        dispatch.assert_called_once_with()

    def test_mismatched_record_refuses_dispatch(self):
        for field, value in (("account", "different"), ("emitter", "different"),
                             ("intent", "different"), ("decision", "STOP"), ("nonce", 1)):
            with self.subTest(field=field):
                dispatch = Mock()
                with self.assertRaises(ValueError):
                    run_destination(self.continuation, {**self.log(self.continuation), field: value},
                                    self.lab, dispatch)
                dispatch.assert_not_called()

    def test_both_engines_must_pass(self):
        with self.assertRaises(ValueError):
            verified_parent(self.first, {**self.second, "status": "PENDING_SOURCE_PROOF"})

    def test_scope_must_match(self):
        with self.assertRaises(ValueError):
            verified_parent(self.first, {**self.second, "checkpointDigest": "other"})

    def test_references_are_held_fixed(self):
        references = {"lab": "lab", "fileSHA256": digest("analysis")}
        simple = classify_references(references)
        joined = classify_references(references, self.parent)
        self.assertEqual((simple["status"], joined["status"]), ("UNRESOLVED", "VERIFIED_PARENT"))
        self.assertEqual(simple["references"], joined["references"])

    def test_stop_cannot_bind_child_terms(self):
        with self.assertRaises(ValueError):
            intent(self.parent, digest("analysis"), {}, {}, "STOP", 1)


if __name__ == "__main__":
    unittest.main()
