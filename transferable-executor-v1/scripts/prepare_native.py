"""Stage a derivative of the exact native SFVP ledger for the paired run."""

import argparse
import hashlib
from pathlib import Path
import shutil

ROOT = Path(__file__).resolve().parents[1]
SOURCE_SHA256 = "033eafe7816a06f7e1b2355a20ae09f143825458a5cff1130556c6a09e46a578"


def replace_once(source, before, after):
    if source.count(before) != 1:
        raise ValueError("The pinned source template differs")
    return source.replace(before, after)


parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument("original_contract", type=Path)
cli = parser.parse_args()
data = cli.original_contract.read_bytes()
if hashlib.sha256(data).hexdigest() != SOURCE_SHA256:
    raise ValueError("The native SFVP source hash differs")
source = data.decode("utf-8")
source = replace_once(source, "pragma solidity 0.8.30;", """pragma solidity 0.8.33;

import {ExecutorAuthority} from "./ExecutorAuthority.sol";""")
source = replace_once(source, "contract SFVPHandoff {", """contract AuthorityAwareSFVPHandoff {
    error ExecutorVersionRefused();
    ExecutorAuthority private immutable executorGate;""")
source = replace_once(source, "constructor(address verifier,bytes32 trustPolicy){",
                       "constructor(address verifier,bytes32 trustPolicy,ExecutorAuthority gate){executorGate=gate;")
start = source.index("        bytes memory sig=a.signature;")
end = source.index("        bytes32 key=keccak256", start)
old = source[start:end].replace("bytes32 d=_digest(a);require", "require")
source = source[:start] + """        bytes32 d=_digest(a);
        if (address(executorGate) != address(0) && signer == address(executorGate.executor())) {
            if (a.signature.length == 0) revert ExecutorVersionRefused();
            (uint64 version,bytes memory approval)=abi.decode(a.signature,(uint64,bytes));
            if (!executorGate.accepts(address(this),d,version,approval)) revert ExecutorVersionRefused();
        } else {
""" + "".join("    " + line + "\n" for line in old.splitlines()) + "        }\n" + source[end:]
target = ROOT / "contracts" / "AuthorityAwareSFVPHandoff.sol"
with target.open("x", encoding="utf-8") as stream:
    stream.write(source)
for name in ("NativeHandoff.sol", "NativeReference.t.sol"):
    shutil.copyfile(ROOT / "native" / name, ROOT / "tests" / name)
if (ROOT / "tests" / "OnchainLabs.t.sol").is_file():
    shutil.copyfile(ROOT / "native" / "NativeOnchainLabs.t.sol", ROOT / "tests" / "NativeOnchainLabs.t.sol")
print("Native derivative SHA-256", hashlib.sha256(target.read_bytes()).hexdigest())
