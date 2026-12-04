# SFVP integration with Onchain Labs (OCL)

An Onchain Lab is a project account whose address stays the same when ownership changes. This integration tests how a receiving service checks a Lab’s decision to start follow-up work and who can approve that work when the Lab is the executor. A reference account provides a second implementation for the executor comparison. The underlying account design is described by Phillip Lee et al. (2026) in [*Onchain Labs: A Smart Account Primitive for Human and AI Agent Research Teams* (arXiv:2612.02549)](https://arxiv.org/abs/2612.02549).

This repository contains two experiments from *Verifiable handoff of settled research agreements across institutional and Ethereum Virtual Machine services*. Both use synthetic accounts and funds. The Scientific Funding and Verification Protocol (SFVP) requires fresh consent and available funds for each follow-up.

| Experiment | What the receiving service checks | Recorded result |
| --- | --- | --- |
| [Dispatch to SQLite](evidence/result.json), Supplement S4.5 | The decision from an Onchain Labs account must match the proposed follow-up. SQLite checks the agreement and funds. | STOP and a mismatched decision withheld dispatch. The direct and account-approved follow-ups each paid 1,053,685 units once, with zero source queries. |
| [Executor authority](transferable-executor-v1/README.md), Supplement S4.6 | The executor signs under its current authority version. Its account address stays fixed as control changes. | A reference account and an Onchain Labs account each ran on two local ledgers. In all four cases, fresh consent led to one payment of 100 units. |

GitHub contributor @ph0ph0 proposed the Lab executor role and the returning-owner case. The tests use a local EVM. The file reference is synthetic. Data Room retrieval and Agent Connect were outside the experiment. Use the fixture identities only with synthetic funds.

## Check the evidence

Run these commands from the repository root with Python 3.11 or later. They use the standard library and work offline.

~~~sh
python3 -I -B scripts/verify_dossier.py
python3 -B -m unittest -v test_adapter
python3 -I -B transferable-executor-v1/scripts/verify_dossier.py
~~~

The checks verify the file hashes, exercise the adapter and compare the retained receipts. The [stage summary](evidence/evidence-summary.json) records the source shutdown, assessments, accounting and payments. The [initial failure](evidence/failure.json) occurred before the Lab phase. The run resumed after verification of the source and direct receipts. Both stages executed once. Supplement S4.5 identifies the original run archive.

## Repeat the dispatch experiment

A new execution requires separate access to the original SFVP and Onchain Labs source. The offline checks above use only this checkout. See the [executor guide](transferable-executor-v1/README.md) to run the reference executor without either upstream repository.

Use Linux AArch64, Python 3.14.4, Forge 1.8.6 and Solc 0.8.33 to match the recorded run. Set these variables to absolute paths:

| Variable | Input |
| --- | --- |
| `SFVP_ROOT` | Original SFVP checkout at `fd64b2f07262f0d59d85d37af8df9cfe4a466e3b`, with its pinned Python environment in `.venv` |
| `LABS_ROOT` | Onchain Labs checkout at `d399cdea66b6e91fb0fa2dd15e99abb8293da9b9`, with its pinned Soldeer dependencies and original lock |
| `FORGE`, `SOLC` | Paths to the two executables |
| `RUN_ROOT` | Owned staging directory outside the input trees, with space for 128 MiB of work above a 10 GiB free-space floor |

~~~sh
"$SFVP_ROOT/.venv/bin/python" -B run.py \
  --study "$SFVP_ROOT/study" --lab-source "$LABS_ROOT" \
  --forge "$FORGE" --solc "$SOLC" \
  --resource-root "$RUN_ROOT" --out "$RUN_ROOT/new-run"
~~~

Use a new output directory. The runner checks the source revisions and study manifest. The recorded execution used a [74-file runtime view](evidence/study-runtime-view.json). For that layout, supply the original repository metadata and add `--study-runtime-view`. The output contains either a result or a failure record and the associated logs.
