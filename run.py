"""Run one local integration comparison. Use existing tools and synthetic identities."""

import argparse
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import shutil
import signal
import subprocess
import sys
import time

from adapter import classify_references, digest, intent, require, run_destination, verified_parent

HERE = Path(__file__).resolve().parent
BASELINE = "fd64b2f07262f0d59d85d37af8df9cfe4a466e3b"
STUDY_MANIFEST = "24589472f6a690c27cee2c05791823895ed841f6a0fc4b6f4f6fe9e4f8782c73"
LAB_COMMIT = "d399cdea66b6e91fb0fa2dd15e99abb8293da9b9"
CAP = 128 * 2**20
BRANCH = "REPLICATE"
RUNTIME_PREFIXES = (
    "common/", "evm/", "institutional/", "v71/consumer/", "v71/sfvp/",
    "v72/backend/", "v72/consumer/", "v72/data/", "v72/schema/", "v72/science/",
    "r6/verifier_b/",
)
RUNTIME_FILES = {
    "requirements-poc.lock", "v72/docs/DATA_PLAN.json", "v72/producer.py",
    "v72/run.py", "v72/worker.py",
}

# Run the second engine in a separate process with the baseline's offline guard.
SECOND_ENGINE = """
import json, sys
from pathlib import Path
sys.path.insert(0, sys.argv[1])
from v72.consumer import guard
guard.install([Path(path).resolve() for path in sys.argv[2:]])
from r6.verifier_b.admission import verify
print(json.dumps({"report": verify(*sys.argv[2:]), "guard": guard.receipt(1, True, guard.self_test())}))
"""


def utc():
    return datetime.now(timezone.utc).isoformat()


def sha(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def read(path, maximum=2**20):
    with path.open("rb") as stream:
        raw = stream.read(maximum + 1)
    require(len(raw) <= maximum, "Receipt exceeds its byte limit")
    return json.loads(raw)


def write(path, value):
    with path.open("x", encoding="utf-8") as stream:
        stream.write(json.dumps(value, sort_keys=True, indent=2, allow_nan=False) + "\n")


def git_head(repo):
    return subprocess.check_output(
        ["git", "-C", str(repo), "rev-parse", "HEAD"], text=True, timeout=15
    ).strip()


def runtime_file(name):
    return name in RUNTIME_FILES or name.startswith(RUNTIME_PREFIXES)


def check_study(study, runtime_only=False):
    manifest = study / "MANIFEST.json"
    require(sha(manifest) == STUDY_MANIFEST, "Baseline study manifest differs")
    for row in read(manifest)["files"]:
        if runtime_only and not runtime_file(row["path"]):
            continue
        path = study / row["path"]
        require(path.resolve(strict=True) == path, "Baseline study path uses a link")
        require(path.is_file() and path.stat().st_size == row["bytes"] and sha(path) == row["sha256"],
                "Baseline file differs: " + row["path"])


def check_budget(output, floor):
    size = sum(path.lstat().st_size for path in output.rglob("*") if path.is_file())
    require(size <= CAP, "Owned files exceed 128 MiB")
    require(shutil.disk_usage(output).free >= floor, "Free disk space is below the approved floor")
    return size


def process(cmd, log, env, cwd, monitor=None, limit=180):
    with log.open("xb") as stream:
        child = subprocess.Popen(cmd, cwd=cwd, env=env, stdin=subprocess.DEVNULL,
                                 stdout=stream, stderr=subprocess.STDOUT, start_new_session=True)
        deadline = time.monotonic() + limit
        try:
            while child.poll() is None:
                require(time.monotonic() < deadline, "Child process timed out")
                require(log.stat().st_size <= 2**20, "Child log exceeds 1 MiB")
                if monitor:
                    monitor()
                time.sleep(0.25)
            require(child.returncode == 0, "Child process failed. See " + log.name)
            require(log.stat().st_size <= 2**20, "Child log exceeds 1 MiB")
        finally:
            if child.poll() is None:
                os.killpg(child.pid, signal.SIGKILL)
                child.wait(timeout=15)


def check_lab(args):
    source = args.lab_source.resolve(strict=True)
    forge = args.forge.resolve(strict=True)
    solc = args.solc.resolve(strict=True)
    require(git_head(source) == LAB_COMMIT, "Onchain Labs revision differs")
    dirty = subprocess.check_output(
        ["git", "-C", str(source), "status", "--porcelain", "--untracked-files=no"],
        text=True, timeout=15,
    )
    require(not dirty.strip(), "Onchain Labs tracked files differ")
    require((source / "dependencies").is_dir(), "Pinned Lab dependencies are absent")
    version = subprocess.check_output([str(solc), "--version"], text=True, timeout=15)
    require("\nVersion: 0.8.33+" in version, "The Lab fixture requires Solc 0.8.33")
    require((source / "remappings.txt").is_file() and (source / "soldeer.lock").is_file(),
            "Pinned Lab build metadata is absent")
    return source, forge, solc


def forge_lab(tools, output, stop, continuation, monitor):
    source, forge, solc = tools
    scratch = output / "forge-work"
    scratch.mkdir()
    (scratch / "test").mkdir()
    for name in ("LabDecision.t.sol", "DecisionRecorder.sol"):
        shutil.copyfile(HERE / name, scratch / "test" / name)
    for name in ("src", "dependencies"):
        (scratch / name).symlink_to(source / name, target_is_directory=True)
    mappings = (source / "remappings.txt").read_text()
    (scratch / "remappings.txt").write_text(mappings + "\nsrc/=src/\n", encoding="utf-8")
    (scratch / "foundry.toml").write_text(
        '[profile.default]\n'
        'src = "src"\ntest = "test"\nlibs = ["dependencies"]\n'
        'auto_detect_remappings = false\noptimizer = true\noptimizer_runs = 200\n'
        'via_ir = true\nevm_version = "prague"\nchain_id = 31337\n'
        'fs_permissions = [{ access = "write", path = "./" }]\n'
        f'allow_paths = [{json.dumps(str(source))}]\n',
        encoding="utf-8",
    )
    # Do not inherit Foundry configuration or credentials from the caller.
    environment = {
        "PATH": os.defpath,
        "FOUNDRY_CONFIG": str(scratch / "foundry.toml"),
        "TMPDIR": str(scratch),
        "SFVP_STOP": digest(stop),
        "SFVP_CONTINUE": digest(continuation),
    }
    process([str(forge), "test", "--offline", "--threads", "1", "--use", str(solc),
             "--match-contract", "LabDecisionTest"], output / "forge.log", environment,
            scratch, monitor)
    binding, recorded_stop, recorded_continue = (
        read(scratch / name) for name in ("binding.json", "stop.json", "continue.json")
    )
    require(binding["chainId"] == 31337, "Lab test EVM chain differs")
    for name, value in (("lab-binding", binding), ("lab-stop", recorded_stop),
                        ("lab-continue", recorded_continue)):
        write(output / (name + ".json"), value)
    build = {
        "commit": LAB_COMMIT,
        "forgeSHA256": sha(forge),
        "solcSHA256": sha(solc),
        "soldeerLockSHA256": sha(source / "soldeer.lock"),
        "traceKind": "Foundry VM event log",
    }
    shutil.rmtree(scratch)
    return binding, recorded_stop, recorded_continue, build


def compare(output, study, tools, monitor, resume=False):
    sys.path.insert(0, str(study))
    from v72 import run as baseline
    from v72.backend.protocol import fixture_key
    from v72.producer import build_lineage, build_parent, make_destination_trust

    source_dir = output / "source"
    route = {
        "runId": output.name, "routeId": "lab-handoff", "index": 0,
        "sourceCommit": BASELINE, "institutionalCodeHash": "0x" + STUDY_MANIFEST,
        "branch": BRANCH, "shareNumerator": 3, "shareDenominator": 5,
        "sourceRecommendation": "STOP", "kind": "institutional",
    }
    label = route["runId"] + ":" + route["routeId"]
    package = output / "parent"
    trust_path = output / "source-checkpoint.json"
    if resume:
        source = read(source_dir / "worker.json")
        shutdown = read(source_dir / "source-process.json")
        trust = read(trust_path)
    else:
        source_dir.mkdir()
        source, shutdown = baseline.worker(
            dict(route, side="source", statePath=str(source_dir / "state"),
                 resultPath=str(source_dir / "worker.json")), source_dir)
        package, trust = build_parent(
            package, source["export"], source["science"], source["economics"],
            source["audit"], source["assessment"], source["source_info"],
            fixture_key(label + ":source:operator"),
        )
        write(trust_path, trust)
    require(shutdown["physicallyStopped"] and shutdown["returnCode"] == 0,
            "Source worker did not shut down")
    suffix = "-resumed" if resume else ""
    result_a = baseline.independent_check("parent", output, package, trust_path)
    write(output / ("parent-a" + suffix + ".json"), result_a)

    def engine_b(name, *paths):
        log = output / (name + ".json")
        process([sys.executable, "-I", "-B", "-c", SECOND_ENGINE, str(study), *map(str, paths)],
                log, os.environ.copy(), output, monitor, limit=45)
        result = read(log)
        require(not result["guard"]["deniedReads"], "Second verifier attempted a forbidden read")
        return result["report"]

    parent = verified_parent(result_a["report"], engine_b("parent-b" + suffix, package, trust_path))
    require(not result_a["audit"]["deniedReads"], "First verifier attempted a forbidden read")
    file_bytes = "0x" + sha(package / "science.json")
    settled_records = [row["recordHash"] for row in source["export"]["records"]
                       if row["record"]["operation"] == "settle"]
    require(len(settled_records) == 1, "Source settlement count differs")
    monitor()

    def destination(name, reuse=False):
        folder = output / name
        destination_pin = folder / "checkpoint.json"
        lineage = folder / "lineage"
        if reuse:
            value = read(folder / "worker.json")
            receipt = read(folder / "destination-process.json")
        else:
            folder.mkdir()
            cfg = dict(route, side="destination", statePath=str(folder / "state"),
                       resultPath=str(folder / "worker.json"), parentPath=str(package),
                       parentReport=result_a["report"], parentTrustPath=str(trust_path),
                       routeRoot=str(output), blockedPaths=[str(source_dir)], blockedEndpoint=None)
            value, receipt = baseline.worker(cfg, folder)
            destination_trust = make_destination_trust(
                value["export"], value["source_info"], fixture_key(label + ":destination:operator"),
                value["destinationTrust"],
            )
            write(destination_pin, destination_trust)
            lineage = build_lineage(
                lineage, package, trust, value["export"], value["science"],
                value["economics"], value["audit"], value["assessment"], destination_trust, BRANCH,
                child_info=value["source_info"],
            )
        require(receipt["physicallyStopped"] and receipt["returnCode"] == 0,
                "Destination worker did not stop")
        require(value["sourceGuard"]["sourceLookupCount"] == 0, "Destination accessed source")
        check_a = baseline.independent_check("lineage", output, lineage, trust_path, destination_pin)
        write(folder / ("lineage-a" + suffix + ".json"), check_a)
        check_b = engine_b(name + "-lineage-b" + suffix, lineage, trust_path, destination_pin)
        require(check_a["report"]["status"] == check_b["status"] == "VERIFIED_LINEAGE",
                "A verifier rejected the destination lineage")
        require(not check_a["audit"]["deniedReads"], "First verifier attempted a forbidden read")
        stage = value["export"]["stages"][value["source_info"]["stageId"]]
        require(stage["termsHash"] == digest(stage["terms"]), "Child terms hash differs")
        require(len(value["export"]["stages"]) == stage["settlementCount"] == 1,
                "Destination does not contain exactly one completed settlement")
        monitor()
        return stage["terms"], value["export"]["domain"], baseline.normal_projection(value)

    terms, domain, direct_result = destination("direct", reuse=resume)
    stop = intent(parent, file_bytes, None, domain, "STOP", 1)
    continuation = intent(parent, file_bytes, terms, domain, "CONTINUE", 2)
    write(output / "intent-stop.json", stop)
    write(output / "intent-continue.json", continuation)
    binding, recorded_stop, recorded_continue, lab_build = forge_lab(tools, output, stop, continuation, monitor)

    def dispatch_forbidden():
        raise RuntimeError("A withheld decision tried to start a destination")

    require(run_destination(stop, recorded_stop, binding, dispatch_forbidden) is None,
            "STOP returned a destination run")
    try:
        run_destination(continuation, recorded_stop, binding, dispatch_forbidden)
    except ValueError:
        pass
    else:
        raise RuntimeError("No matching Lab authorization was required")
    gated = run_destination(continuation, recorded_continue, binding, lambda: destination("lab-gated"))
    require(gated == (terms, domain, direct_result), "Gated outcome differs from direct outcome")
    references = {
        "lab": binding["oclId"], "file": continuation["file"],
        "settlementRecordHash": settled_records[0],
    }
    return {
        "status": "PASS", "finishedUTC": utc(), "baseline": BASELINE,
        "studyManifestSHA256": STUDY_MANIFEST, "labBuild": lab_build,
        "sourceStoppedBeforeVerification": True, "verifiedParent": parent,
        "referenceComparison": {
            "referencesOnly": classify_references(references),
            "withVerifiedAgreement": classify_references(references, parent),
            "scope": "Synthetic file and institutional payment references, evaluated by the adapter.",
        },
        "controls": {"stopDispatched": False, "differentDecisionDispatched": False,
                     "directSettlements": 1, "labGatedSettlements": 1,
                     "matchingTermsAndAccounting": True},
        "peakScope": "Bounded local integration. Lab action used a Foundry VM event.",
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--study", type=Path, required=True, help="Study directory from the pinned original repository")
    parser.add_argument("--lab-source", type=Path, required=True, help="Pinned Onchain Labs checkout with its existing dependencies")
    parser.add_argument("--forge", type=Path, required=True)
    parser.add_argument("--solc", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--free-space-floor-gib", type=int, choices=(9, 10), default=10,
                        help="Use 9 only with authorization for this run")
    parser.add_argument("--resource-root", type=Path, help="Owned staging directory for the total byte cap")
    parser.add_argument("--study-runtime-view", action="store_true",
                        help="Use the verified read-only study subset for this experiment")
    parser.add_argument("--resume-before-lab", action="store_true",
                        help="Resume the run stopped by the initial file digest formatting error")
    args = parser.parse_args()
    require(__debug__, "Use Python without -O")
    study = args.study.resolve(strict=True)
    output = args.out.absolute()
    require(output != study and not output.is_relative_to(study.parent)
            and not output.is_relative_to(args.lab_source.resolve())
            and not any(path.is_symlink() for path in (output, *output.parents)),
            "Use a new output directory outside all input trees")
    floor = args.free_space_floor_gib * 2**30
    resource_root = args.resource_root.resolve(strict=True) if args.resource_root else output
    require(output.is_relative_to(resource_root), "Resource root must contain output")
    require(shutil.disk_usage(output.parent).free >= floor + CAP,
            "The approved storage floor plus 128 MiB must be free")
    peak = 0
    minimum_free = shutil.disk_usage(output.parent).free

    def monitor():
        nonlocal peak, minimum_free
        peak = max(peak, check_budget(resource_root, floor))
        minimum_free = min(minimum_free, shutil.disk_usage(resource_root).free)
    require(git_head(study.parent) == BASELINE, "Baseline checkout differs")
    check_study(study, args.study_runtime_view)
    tools = check_lab(args)
    sys.dont_write_bytecode = True
    for variable in ("PYTHONPATH", "PYTHONHOME", "PYTHONOPTIMIZE"):
        os.environ.pop(variable, None)
    os.environ.update(PYTHONDONTWRITEBYTECODE="1", OPENBLAS_NUM_THREADS="1", OMP_NUM_THREADS="1")
    if args.resume_before_lab:
        prior = read(output / "failure.json")
        require(prior["status"] == "FAIL" and prior["error"] == "Invalid file digest"
                and not (output / "intent-stop.json").exists()
                and not (output / "lab-gated").exists(), "Output is not the supported resume point")
    else:
        output.mkdir(mode=0o700)
    try:
        monitor()
        result = compare(output, study, tools, monitor, args.resume_before_lab)
        check_study(study, args.study_runtime_view)
        result["finalOutputBytes"] = check_budget(output, floor)
        monitor()
        result["resumedBeforeLab"] = args.resume_before_lab
        result["studyRuntimeView"] = args.study_runtime_view
        result["resources"] = {"freeFloorBytes": floor, "sampledMinimumFreeBytes": minimum_free,
                               "sampledPeakOwnedBytes": peak, "capBytes": CAP, "workers": 1}
        write(output / "result.json", result)
    except BaseException as error:
        failure_name = "resume-failure.json" if args.resume_before_lab else "failure.json"
        write(output / failure_name, {"status": "FAIL", "time": utc(), "error": str(error)})
        raise
    print(output / "result.json")


if __name__ == "__main__":
    main()
