"""Join a synthetic Lab decision to an independently verified SFVP parent."""

import hashlib
import json
import re

BINDINGS = (
    "parentDigest", "checkpointDigest", "parentEvidenceHash",
    "parentPolicyHash", "proofTier", "sourceKind",
)


def require(condition, message):
    if not condition:
        raise ValueError(message)


def canonical(value):
    return json.dumps(value, sort_keys=True, separators=(",", ":"), allow_nan=False).encode()


def digest(value):
    return "0x" + hashlib.sha256(canonical(value)).hexdigest()


def verified_parent(engine_a, engine_b):
    for report in (engine_a, engine_b):
        require(report["status"] == "VERIFIED_PARENT", "Parent is not verified")
    require(all(engine_a[key] == engine_b[key] for key in BINDINGS), "Parent bindings differ")
    result = {key: engine_a[key] for key in BINDINGS}
    settlement = engine_b["authoritative"]
    require(settlement["status"] == 4 and settlement["settlementCount"] == 1
            and settlement["compliant"] is True, "Parent settlement is not eligible")
    return result


def classify_references(references, parent=None):
    """Report which obligation was established from the supplied evidence."""
    if parent is None:
        return {"status": "UNRESOLVED", "references": references,
                "missing": ["agreed terms", "original assent", "assessment", "settlement binding"]}
    return {"status": "VERIFIED_PARENT", "references": references, "bindings": parent}


def intent(parent, file_digest, child_terms, destination_domain, choice, nonce):
    require(choice in ("STOP", "CONTINUE"), "Unknown decision")
    require(type(nonce) is int and 0 < nonce < 2**64, "Invalid nonce")
    require(re.fullmatch("0x[0-9a-f]{64}", file_digest), "Invalid file digest")
    require((choice == "STOP") == (child_terms is None),
            "Decision and child terms differ")
    if child_terms is not None:
        require(child_terms["parentDigest"] == parent["parentDigest"]
                and child_terms["sourceCheckpointDigest"] == parent["checkpointDigest"]
                and child_terms["previousEvidenceHash"] == parent["parentEvidenceHash"]
                and child_terms["parentPolicyHash"] == parent["parentPolicyHash"],
                "Child terms do not bind the verified parent")
    return {
        "format": "sfvp-lab-decision/1",
        "parent": parent,
        "file": {"id": "synthetic:sfvp-parent-science", "version": 1, "sha256": file_digest},
        "destinationDomain": destination_domain,
        "childTermsHash": digest(child_terms) if child_terms is not None else None,
        "decision": choice,
        "nonce": nonce,
    }


def authorize(candidate, witness, lab_binding):
    """Check a log read by the owned EVM harness against independent test inputs."""
    require(witness["account"] == lab_binding["account"]
            and witness["emitter"] == lab_binding["recorder"], "Lab or recorder differs")
    require(type(witness["nonce"]) is int and witness["nonce"] == candidate["nonce"],
            "Lab decision nonce differs")
    require(witness["decision"] == candidate["decision"], "Lab decision differs")
    require(witness["intent"] == digest(candidate), "Lab intent differs")
    return candidate["decision"]


def run_destination(candidate, witness, lab_binding, continue_with):
    """Gate dispatch to the existing destination procedure."""
    if authorize(candidate, witness, lab_binding) == "STOP":
        return None
    return continue_with()
