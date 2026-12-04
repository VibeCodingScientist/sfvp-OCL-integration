"""Prepare the isolated Labs variant from its pinned source and dependencies."""

import argparse
import hashlib
import json
from pathlib import Path
import shutil

LOCK_SHA256 = "a03de6b5ac9a4dbe9665c639559a60414cf6df0a4f25078befa1fbd5059c7017"
ROOT = Path(__file__).resolve().parents[1]

parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument("inputs", type=Path)
cli = parser.parse_args()
inputs = cli.inputs.resolve(strict=True)
if hashlib.sha256((inputs / "soldeer.lock").read_bytes()).hexdigest() != LOCK_SHA256:
    raise ValueError("Lab dependency lock differs from the pinned digest")
if not (inputs / "dependencies").is_dir():
    raise ValueError("Stage the dependencies before preparing the fixture")

pins = json.loads((ROOT / "evidence" / "environment.json").read_text(encoding="utf-8"))
original = (inputs / "src" / "NFT" / "LabNFT.sol").read_bytes()
if hashlib.sha256(original).hexdigest() != pins["originalLabNFTSHA256"]:
    raise ValueError("LabNFT source differs from the recorded revision")

stage = ROOT / "upstream"
stage.mkdir()
shutil.copytree(inputs / "src", stage / "src")
(stage / "dependencies").symlink_to(inputs / "dependencies", target_is_directory=True)
nft = stage / "src" / "NFT" / "LabNFT.sol"
source = nft.read_text(encoding="utf-8")
hook = "    function _beforeTokenTransfer(address from, address to, uint256 tokenId) internal override {\n"
if source.count(hook) != 1 or "sfvpAuthorityVersion" in source:
    raise ValueError("The pinned transfer hook differs")
counter = "    // Experimental authority counter for the SFVP fixture.\n"
counter += "    mapping(uint256 => uint64) public sfvpAuthorityVersion;\n\n"
step = "        if (from != to) ++sfvpAuthorityVersion[tokenId];\n"
instrumented = source.replace(hook, counter + hook + step).encode("utf-8")
if hashlib.sha256(instrumented).hexdigest() != pins["instrumentedLabNFTSHA256"]:
    raise ValueError("Instrumented LabNFT differs from the recorded fixture")
nft.write_bytes(instrumented)
mapping = (inputs / "remappings.txt").read_text(encoding="utf-8")
(ROOT / "remappings.txt").write_text(
    mapping.replace("=dependencies/", "=upstream/dependencies/") + "\nsrc/=upstream/src/\n",
    encoding="utf-8",
)
with (ROOT / "foundry.toml").open("a", encoding="utf-8") as config:
    config.write(f'allow_paths = ["{inputs / "dependencies"}"]\n')
shutil.copyfile(ROOT / "implementations" / "onchain-labs" / "OnchainLabs.t.sol",
                ROOT / "tests" / "OnchainLabs.t.sol")
print("Pinned LabNFT SHA-256", hashlib.sha256(source.encode()).hexdigest())
print("Instrumented fixture SHA-256", hashlib.sha256(nft.read_bytes()).hexdigest())
