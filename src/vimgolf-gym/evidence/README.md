# Evidence

Every number in the adapter README and the pull request maps to a file here. Produced on an
x86_64 Ubuntu 24.04 host, in the same image the tasks use.

**The oracle result applies to adapter revision `a9f6a6a` plus the grading-isolation fix on top
of it** (this commit). Commits after it do not re-run the oracle, so read the result as pinned to
the tree that produced these logs, not to whatever `HEAD` is.

| File | What it supports |
|---|---|
| `oracle-run-chain.log` | The whole final run, with the expected counts written on line 1 before it started: 313 tasks, mean 1.000, 0 exceptions, isolation verified. All of them matched. |
| `oracle-run-raw.log` | Harbor's own summary table for that run: 313 trials, 0 exceptions, mean 1.000, all 313 at reward 1.0. |
| `oracle-per-task.json` | One row per task from its own `verifier/reward.txt` and `grading_report.json`: 313 rows, all `reward 1.0`, all `outcome: solved`, all `isolation: verified`. Derived from the job's artifacts rather than the progress bar. |
| `oracle-job-result.json` | Harbor's unmodified `result.json` for the same job. |
| `tasklist-rebuild.log` | How the 313 tasks were selected out of 612, with a per-challenge line and the exclusion tally: 218 over budget, 52 replay mismatch, 5 timeout, 23 name the benchmark, 1 carries upstream identifiers. |
| `leakcheck-full.log` | Benchmark-identity scan over the generated dataset: 313 tasks, 939 agent-visible files, 0 findings, 0 filenames outside the allowlist. |
| `isolation-checks.log` | The reward hack scoring 0, the shipped oracle solution still scoring 1 as a negative control, and the isolation self-check refusing to grade when the locale copy is removed. |
| `leakcheck-guard-negative-controls.log` | The identity scan throwing on a seeded real corpus id, and *not* throwing on hex-shaped strings that are not ids. |
| `selftests-in-task-image.log` | The 15 self-tests run where grading runs. The replay tests report `ok` here; on a host without `chroot` they skip and an inverse test asserts the unavailable path instead, so neither environment passes vacuously. |
| `local-checks.log` | Task generation (313), the parity split (27), the identity scan, the self-tests and the repo validator on a second host and OS. |
| `reward-hack-probe.md` | The exploit this adapter's grading had, how it was measured, why removing `target.txt` does not fix it, and what the fix does and does not cover. |

## Reading the guards

Two checks exist only to fail, and both are shown failing rather than described:

- `isolation-checks.log` section C — with the locale copy stripped out of the replay root, the
  self-check reports `encoding differs inside the replay root (encoding=latin1 vs
  encoding=utf-8)` and refuses to grade. Without that guard this showed up only as three
  unrelated-looking task failures.
- `leakcheck-guard-negative-controls.log` — a seeded corpus id makes the identity scan throw.

## Not here

Parity. It has not been run, `parity_experiment.json` is absent, and the `parity_costs` figure in
`adapter_metadata.json` is an estimate with its arithmetic recorded in that file's notes, not a
measurement.
