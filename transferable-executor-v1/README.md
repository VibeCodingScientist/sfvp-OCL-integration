# Transferable executor authority, version 1

This separate experiment keeps the executor account address fixed when its
controller changes. The destination accepts approval only for the current
authority version, the agreement and the receiving ledger. The destination
pays the executor account in synthetic units.

The reference account updates its authority version when its controller
changes. The optional Onchain Labs fixture uses the pinned account code at
d399cdea66b6e91fb0fa2dd15e99abb8293da9b9. Its isolated LabNFT copy adds a
test-only authority counter in the transfer hook. Source pins and receipt
interpretation are part of the review evidence.

## Results from Linux

| Ledger | Executor implementation | Authority version at source and destination | Follow-up payment | Follow-up settlements | Final reserve |
| --- | --- | --- | ---: | ---: | ---: |
| Reduced fixture | Reference | 1 → 4 | 100 | 1 | 0 |
| Reduced fixture | Onchain Labs | 1 → 4 | 100 | 1 | 0 |
| Native SFVP derivative | Reference | 1 → 4 | 100 | 1 | 0 |
| Native SFVP derivative | Onchain Labs | 1 → 4 | 100 | 1 | 0 |

Each row has a separate source and destination process. The source settles
the first agreement. After that process exits, a trusted observer records the
SHA-256 digest of the export. The destination reads the export and checks the
digest. The executor address stays fixed within each pair. Control changes
from A to B, back to A, and then to B. The earlier approval fails after the
first transfer and when A regains control. Missing consent also fails. B
can approve the follow-up under version 4. A second settlement attempt fails.

The native runs use the SFVP agreement, import, assessment and settlement
functions from the pinned ledger. The derivative adds a signature check for
the configured executor and uses compiler version 0.8.33. The other roles
use the ledger's wallet signatures. Each refused import leaves the parent
and import nonce available, the stage absent, and all 100 units available.
The settlement receipt records the payment to the executor account.

The four rows are deterministic engineering cases. Source and destination
use separate simulated EVM states with the same account setup. The observer
and importer are trusted test roles. A claim about independently authenticated
historic chain state would require an external trust root and a verifier for
the state evidence. A live workflow would require actual Data Room and
Agent Connect records. The original decision-adapter study has its own
runner, results and verification procedure in the repository root.

## Verify the retained evidence

Run this command in this directory. It uses the Python standard library.

~~~sh
python3 -I -B scripts/verify_dossier.py
~~~

The [manifest](REVIEW_MANIFEST.json) pins the source and receipts.
Each run folder contains the source export, checkpoint, destination receipt and combined result. The [phase records](evidence/phases.json) contain the passing test and suite result for each original process, with the SHA-256 of its full compiler log. The [repeat-run receipt](evidence/reproduction.json) records a separate execution.

## Reproduce the four runs

Use Linux AArch64, Python 3.10 or later, Forge 1.8.6 and Solc 0.8.33.
[Environment and source hashes](evidence/environment.json) identify the
binaries and the derived ledger. Set `FORGE` and `SOLC` to their absolute
paths. Set `STAGING_ROOT` to a new owned directory on a volume with at least
10 GiB plus 128 MiB free. The runner uses one worker and samples disk use.
Keep all temporary source and dependency files under that directory.

From this directory, copy the experiment inputs into an empty working
directory. Keep the retained evidence in the checkout.

~~~sh
mkdir -p "$STAGING_ROOT/run/evidence"
cp evidence/environment.json "$STAGING_ROOT/run/evidence/"
cp -R contracts native tests scripts implementations foundry.toml "$STAGING_ROOT/run/"
cd "$STAGING_ROOT/run"
~~~

For the reduced reference fixture alone, run `python3 -I -B scripts/run_pair.py reference --resource-root "$STAGING_ROOT" --forge "$FORGE" --solc "$SOLC"`. This case uses only the supplied source and the two executables. For all four runs, prepare these inputs
before starting Forge. Use the standalone study for the SFVP contract. The Onchain Labs account fixture also needs read access to the pinned Labs source.

1. For the Onchain Labs cases, use the Onchain Labs revision in `evidence/environment.json`. Set `LABS_ROOT` to that checkout. Create `$STAGING_ROOT/labs`. From the checkout, copy the pinned `src/`, `foundry.toml`, `remappings.txt` and `soldeer.lock` to that directory. In the copy, save the three configuration files, run `"$FORGE" soldeer install`, then restore those three files. Keep the installed `dependencies/`. From the run directory, run `python3 -I -B scripts/prepare_labs.py "$STAGING_ROOT/labs"`.
2. For the native ledger cases, obtain `study/v72/contracts/src/SFVPHandoff.sol` from the SFVP revision recorded in `evidence/environment.json`. Save it as `$STAGING_ROOT/original.sol`. Run `python3 -I -B scripts/prepare_native.py "$STAGING_ROOT/original.sol"`. The script checks the original bytes and writes the derivative.
3. Run the four pairs in sequence. Each pair needs an unused evidence directory. Use a new working directory for another attempt.

~~~sh
for account in reference onchain-labs; do
  python3 -I -B scripts/run_pair.py "$account" \
    --resource-root "$STAGING_ROOT" --forge "$FORGE" --solc "$SOLC" || exit 1
  python3 -I -B scripts/run_pair.py "$account" --native \
    --resource-root "$STAGING_ROOT" --forge "$FORGE" --solc "$SOLC" || exit 1
done
~~~

Compare the new `source.json`, `checkpoint.txt` and `destination.json`
in each evidence folder with the corresponding retained files. A fresh GitHub
source archive reproduced all 12 files byte for byte on the same Linux host
with the staged dependencies. The [repeat-run receipt](evidence/reproduction.json)
identifies the tested commit and shows one pass per phase. Run time, gas
reported for a test harness, and sampled storage are properties of the run.
