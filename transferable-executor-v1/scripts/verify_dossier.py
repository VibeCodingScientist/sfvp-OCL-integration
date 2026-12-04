"""Check source and receipt hashes and the common experiment outcome."""

import hashlib
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def read(path):
    return json.loads(path.read_text(encoding="utf-8"))


def require(condition, message):
    if not condition:
        raise ValueError(message)


def verify():
    manifest = read(ROOT / "REVIEW_MANIFEST.json")
    for path, expected in manifest["sha256"].items():
        item = ROOT / path
        require(item.is_relative_to(ROOT) and item.resolve(strict=True) == item, f"Invalid path: {path}")
        require(digest(item) == expected, f"File differs: {path}")
    account_names = ("reference", "onchain-labs")
    expected_runs = [*account_names, *("native-" + name for name in account_names)]
    require(sorted(manifest["runs"]) == sorted(expected_runs), "The four run records are required")
    repeat = read(ROOT / "evidence" / "reproduction.json")
    require(set(repeat["runs"]) == set(expected_runs), "Repeat records differ")
    phases = read(ROOT / "evidence" / "phases.json")
    require(set(phases) == set(expected_runs), "Phase records differ")
    for label in expected_runs:
        folder = ROOT / "evidence" / label
        source, destination, result = (read(folder / name) for name in
                                       ("source.json", "destination.json", "result.json"))
        reproduced = repeat["runs"][label]
        compared = ("source.json", "checkpoint.txt", "destination.json")
        require(reproduced["matchedSHA256"] == {name: digest(folder / name) for name in compared},
                f"Repeat output differs: {label}")
        require(0 < reproduced["peakSampledOwnedBytes"] <= 128 * 2**20,
                f"Repeat resource sample differs: {label}")
        native = label.startswith("native-")
        name = label.removeprefix("native-")
        require(result["implementation"] == name, f"Implementation differs: {label}")
        expected_scope = ("Versioned native SFVP derivative" if native else "Synthetic fixture ledger")
        require(result["scope"].startswith(expected_scope), f"Ledger differs: {label}")
        prefix = "testNative" if native else "test"
        for phase, test in (("source", "SourceExport"), ("destination", "DestinationAfterSourceStops")):
            record = phases[label][phase]
            require(record["test"].startswith(f"[PASS] {prefix}{test}() ")
                    and "1 passed; 0 failed; 0 skipped" in record["suite"],
                    f"Expected one passing {phase} test: {label}")
        checkpoint = digest(folder / "source.json")
        require((folder / "checkpoint.txt").read_text().strip() == checkpoint, f"Checkpoint differs: {label}")
        require(result["sourceExportSHA256"] == checkpoint and result["sourceProcessExitedBeforeDestination"],
                f"Source record differs: {label}")
        require(result["source"] == source and result["destination"] == destination,
                f"Result and receipt differ: {label}")
        require(destination["sourceCheckpoint"] == "0x" + checkpoint, f"Destination pin differs: {label}")
        require(source["executor"] == destination["executor"] and source["paidUnits"] == destination["paidUnits"] == 100,
                f"Settlement scope differs: {label}")
        require(source["settlements"] == destination["settlements"] == 1 and destination["reserves"] == 0,
                f"Settlement count or reserve differs: {label}")
        require(destination["authorityVersion"] == source["authorityVersionAtAcceptance"] + 3,
                f"Authority version differs: {label}")
        require(result["peakSampledOwnedBytes"] <= 128 * 2**20, f"Resource sample differs: {label}")
    print(f"Verified {len(manifest['sha256'])} file hashes and {len(manifest['runs'])} paired run receipts, including 12 repeat-run file hashes.")


if __name__ == "__main__":
    verify()
