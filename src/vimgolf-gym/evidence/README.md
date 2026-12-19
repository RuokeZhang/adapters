# Evidence

Every number in the adapter README and the pull request maps to a file here. Produced on an
x86_64 Ubuntu 24.04 host, in the same image the tasks use, except `local-checks.log`.

**The oracle result applies to adapter revision `a9f6a6a` plus the two grading-isolation fixes on
top of it** (this commit). Commits after it do not re-run the oracle, so read the result as pinned
to the tree that produced these logs, not to whatever `HEAD` is.

One caveat on that pinning, because the hashes in the logs do not all match. The dataset the
313-task oracle run executed was generated from source that differs from this commit in two
places, neither of which grading logic or the oracle agent reads: `grade.py`'s module docstring,
and one sentence of the agent-facing instruction (the run host's template had not been updated
since `a9f6a6a`). `oracle-run-vs-committed.patch` is the whole difference. Everything else below
— the isolation checks, the identity scan and the in-image self-tests — ran against this commit's
tree, which generates the same dataset on both hosts (tree hash `e78c8ad1…` in
`leakcheck-full.log`, `isolation-checks-manifest.log` and `local-checks.log`).

| File | What it supports |
|---|---|
| `oracle-run-chain.log` | The whole final run, with the expected counts written on line 1 before it started: 313 tasks, mean 1.000, 0 exceptions, isolation verified. All of them matched. |
| `oracle-run-raw.log` | Harbor's own summary table for that run: 313 trials, 0 exceptions, mean 1.000, all 313 at reward 1.0. |
| `oracle-per-task.json` | One row per trial from its own `verifier/reward.txt` and `grading_report.json`, scoped to that run's job directory rather than a time window. |
| `oracle-per-task-verify.log` | The reconciliation of that file: 313 trials, 313 distinct tasks, 313 at reward 1, 313 `solved`, 313 `isolation: verified`, 313 `replayed`. `ASSERTIONS_DECLARED 6`, `ASSERTIONS_FAILED 0`. |
| `oracle-job-result.json` | Harbor's unmodified `result.json` for the same job. |
| `tasklist-rebuild.log` | How the 313 tasks were selected out of 612, with a per-challenge line and the exclusion tally: 218 over budget, 52 replay mismatch, 5 timeout, 23 name the benchmark, 1 carries upstream identifiers. |
| `leakcheck-full.log` | Benchmark-identity scan over the dataset this commit generates: 313 tasks, 939 agent-visible files, 0 findings, 0 filenames outside the allowlist. |
| `isolation-checks-manifest.log` | Six cases after the second fix, A–D against the real `tests/test.sh`: a **new** file planted in the runtime scores 0, an **altered** runtime file refuses to grade, the workspace read scores 0, the oracle solution still scores 1; then the two guards in the next section. `ASSERTIONS_DECLARED 6`, `ASSERTIONS_FAILED 0`. |
| `isolation-checks.log` | The same kind of check against the first isolation fix, kept as the record of what that fix did and did not stop. Superseded by the row above. |
| `leakcheck-guard-negative-controls.log` | The identity scan throwing on a seeded real corpus id, and *not* throwing on hex-shaped strings that are not ids. |
| `selftests-in-task-image.log` | The 17 self-tests run where grading runs: 16 `ok`, and 1 skip, which is the inverse test that only applies where `chroot` is unavailable. On a developer machine the seven replay tests skip instead and the run shows `OK (skipped=7)` — that is **not** evidence that the isolation works, which is why this log exists. |
| `local-checks.log` | Task generation (313), the parity split (27), the identity scan, the self-tests and the repo validator on a second host and OS (macOS). |
| `oracle-run-vs-committed.patch` | The entire source difference between the oracle run and this commit, described above. |
| `scripts/` | The scripts that produced `isolation-checks-manifest.log` and `oracle-per-task-verify.log`, byte-identical to what ran. They assume the run host's layout (`~/vimgolf-work`, a locally built image tag). |
| `reward-hack-probe.md` | Both exploits this adapter's grading had — the workspace read, and the file planted in the copied runtime that defeated the first fix — how each was measured, why the obvious mitigations fail, and what the fix does and does not cover. |

## Reading the guards

Three checks exist only to fail, and each is shown failing rather than described:

- `isolation-checks-manifest.log` case E — with the locale prefix stripped out of the replay
  root, the self-check reports `encoding differs inside the replay root (encoding=latin1 vs
  encoding=utf-8)` and refuses to grade. Without that guard the missing locale showed up only as
  three unrelated-looking task failures.
- `isolation-checks-manifest.log` case F — with the manifest filter replaced by the pre-fix
  wholesale copy, the planted file is readable from inside the replay root again. Case A is only
  evidence because this one fires.
- `leakcheck-guard-negative-controls.log` — a seeded corpus id makes the identity scan throw.

## Not here

Parity. It has not been run, `parity_experiment.json` is absent, and the `parity_costs` figure in
`adapter_metadata.json` is an estimate with its arithmetic recorded in that file's notes, not a
measurement.
