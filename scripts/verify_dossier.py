"""Check the reviewed files and the consistency of the retained receipts."""

import hashlib
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from adapter import authorize, require, run_destination


def read(path):
    return json.loads((ROOT / path).read_text(encoding="utf-8"))


def check_files():
    rows = read("REVIEW_MANIFEST.json")["files"]
    for row in rows:
        path = ROOT / row["path"]
        require(path.resolve(strict=True) == path and path.is_relative_to(ROOT),
                f"Invalid review path: {row['path']}")
        data = path.read_bytes()
        require(len(data) == row["bytes"] and hashlib.sha256(data).hexdigest() == row["sha256"],
                f"File differs: {row['path']}")
    return len(rows)


def check_run():
    binding = read("evidence/lab-binding.json")
    stop = read("evidence/intent-stop.json")
    continuation = read("evidence/intent-continue.json")
    stop_log = read("evidence/lab-stop.json")
    continue_log = read("evidence/lab-continue.json")
    result = read("evidence/result.json")
    summary = read("evidence/evidence-summary.json")
    require(stop["parent"] == continuation["parent"] == result["verifiedParent"],
            "The intents do not reference the retained verified agreement")
    require(authorize(stop, stop_log, binding) == "STOP", "The retained STOP differs")
    require(authorize(continuation, continue_log, binding) == "CONTINUE",
            "The retained CONTINUE differs")

    actions = []

    def dispatch():
        actions.append("dispatched")

    run_destination(stop, stop_log, binding, dispatch)
    require(not actions, "STOP called the destination")
    try:
        run_destination(continuation, stop_log, binding, dispatch)
    except ValueError:
        pass
    else:
        raise ValueError("The mismatched decision was accepted")
    require(not actions, "A mismatched decision called the destination")
    run_destination(continuation, continue_log, binding, dispatch)
    require(actions == ["dispatched"], "The matching decision did not call the destination once")

    require(result["status"] == summary["status"] == "PASS", "Retained result differs")
    require(result["sourceStoppedBeforeVerification"] and summary["sourceStoppedBeforeDestinations"],
            "The retained receipts do not show source shutdown")
    controls = result["controls"]
    require(controls["stopDispatched"] is False and controls["differentDecisionDispatched"] is False,
            "The retained refusal controls differ")
    require(controls["matchingTermsAndAccounting"] is True, "The retained comparison differs")
    direct, gated = (summary["stages"][name] for name in ("direct", "lab-gated"))
    require(direct == gated, "The retained destination summaries differ")
    require(controls["directSettlements"] == controls["labGatedSettlements"]
            == direct["settlementCount"] == 1, "The retained settlement counts differ")
    require(direct["paidUnits"] == 1_053_685 and direct["sourceLookups"] == 0,
            "The retained settlement amount or source-query count differs")
    require(read("evidence/failure.json")["error"] == "Invalid file digest"
            and result["resumedBeforeLab"], "The retained failure or resume marker differs")


if __name__ == "__main__":
    count = check_files()
    check_run()
    print(f"Verified {count} review files and the retained decision and settlement receipts.")
