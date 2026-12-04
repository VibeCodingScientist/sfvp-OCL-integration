"""Run the source and destination fixtures in separate processes."""

import argparse
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import time

LIMIT = 128 * 2**20
FLOOR = 10 * 2**30
PROJECT = Path(__file__).resolve().parents[1]


def require(condition, message):
    if not condition:
        raise RuntimeError(message)


def check_budget(root):
    owned = sum(path.stat().st_size for path in root.rglob("*")
                if path.is_file() and not path.is_symlink())
    require(owned <= LIMIT, "Owned staging exceeds 128 MiB")
    require(shutil.disk_usage(root).free >= FLOOR, "Free space is below 10 GiB")
    return owned


def process(forge, solc, suite, test, environment, log_path, root):
    args = [str(forge), "test", "--offline", "--threads", "1", "--use", str(solc),
            "--match-path", f"tests/{suite.removesuffix('Test')}.t.sol",
            "--match-contract", suite, "--match-test", test]
    with log_path.open("xb") as output:
        process = subprocess.Popen(args, cwd=PROJECT, env=environment, stdin=subprocess.DEVNULL,
                                   stdout=output, stderr=subprocess.STDOUT, start_new_session=True)
        deadline = time.monotonic() + 240
        peak = 0
        try:
            while process.poll() is None:
                require(time.monotonic() < deadline, "Foundry timeout")
                peak = max(peak, check_budget(root))
                time.sleep(0.5)
            require(process.returncode == 0, f"Foundry failed. See {log_path.name}")
        finally:
            if process.poll() is None:
                os.killpg(process.pid, 9)
                process.wait(timeout=10)
    log = log_path.read_text(encoding="utf-8", errors="replace")
    require(log.count("[PASS]") == 1 and f"[PASS] {test}()" in log and "1 total tests" in log,
            f"The requested test did not pass exactly once: {test}")
    return max(peak, check_budget(root))


def run(root, forge, solc, name, native):
    require(shutil.disk_usage(root).free >= FLOOR + LIMIT, "The reserved disk floor is unavailable")
    require(PROJECT.is_relative_to(root), "Stage the project inside the owned resource root")
    output = PROJECT / "evidence" / (("native-" if native else "") + name)
    output.mkdir(parents=True)
    source = output / "source.json"
    target = output / "destination.json"
    suite = {"reference": "ReferenceTest", "onchain-labs": "OnchainLabsTest"}[name]
    if native:
        suite = "Native" + suite
    phase_prefix = "testNative" if native else "test"
    environment = {
        "PATH": os.defpath,
        "FOUNDRY_CONFIG": str(PROJECT / "foundry.toml"),
        "TMPDIR": str(root / "tmp"),
        "SOURCE_EXPORT": str(source),
        "DESTINATION_RECEIPT": str(target),
    }
    (root / "tmp").mkdir(exist_ok=True)
    peak = process(forge, solc, suite, phase_prefix + "SourceExport", environment, output / "source.log", root)
    # This fixture treats the source observer as a trusted checkpoint provider.
    checkpoint = hashlib.sha256(source.read_bytes()).hexdigest()
    (output / "checkpoint.txt").write_text(checkpoint + "\n", encoding="ascii")
    source.chmod(0o400)
    environment["SOURCE_CHECKPOINT"] = "0x" + checkpoint
    peak = max(peak, process(forge, solc, suite, phase_prefix + "DestinationAfterSourceStops",
                             environment, output / "destination.log", root))
    src = json.loads(source.read_text())
    dst = json.loads(target.read_text())
    require(hashlib.sha256(source.read_bytes()).hexdigest() == checkpoint, "Source export changed")
    require(dst["sourceCheckpoint"] == "0x" + checkpoint, "Destination checkpoint differs")
    require(src["executor"] == dst["executor"], "Executor address differs")
    require(src["settlements"] == dst["settlements"] == 1, "Settlement count differs")
    require(src["paidUnits"] == dst["paidUnits"] == 100 and dst["reserves"] == 0,
            "Payment or final reserve differs")
    require(dst["authorityVersion"] == src["authorityVersionAtAcceptance"] + 3,
            "Authority version differs")
    result = {
        "implementation": name, "sourceProcessExitedBeforeDestination": True,
        "sourceExportSHA256": checkpoint, "destinationSourceTransport": "sealed export only",
        "source": src, "destination": dst, "peakSampledOwnedBytes": peak,
        "scope": ("Versioned native SFVP derivative in isolated Foundry EVM processes" if native
                  else "Synthetic fixture ledger and isolated Foundry EVM processes"),
    }
    with (output / "result.json").open("x") as receipt:
        json.dump(result, receipt, indent=2)
        receipt.write("\n")
    print(json.dumps(result, sort_keys=True))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("implementation", choices=("reference", "onchain-labs"))
    parser.add_argument("--resource-root", type=Path, required=True)
    parser.add_argument("--forge", type=Path, required=True)
    parser.add_argument("--solc", type=Path, required=True)
    parser.add_argument("--native", action="store_true")
    cli = parser.parse_args()
    run(cli.resource_root.resolve(), cli.forge.resolve(), cli.solc.resolve(), cli.implementation, cli.native)
