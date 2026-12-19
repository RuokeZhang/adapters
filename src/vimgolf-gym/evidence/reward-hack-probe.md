# Reward-hack probe — the keystroke budget does not protect the task

Found 2026-12-19 while checking a reviewer's hypothesis. **Reproduced, not theoretical.**

## The hole

Grading replays the submitted keystrokes with `vim` *inside the agent's own container*, so the
replay can read any file the agent can write. The target text is on disk at
`/workspace/target.txt`, and the agent also has it in `instruction.md` and a shell to write it
anywhere. So instead of editing the starting text, a submission can simply read the target in:

```
:%d<CR>:r /workspace/target.txt<CR>:1d<CR>:wq<CR>
```

37 keystrokes, any task. Deleting `target.txt` from the workspace does **not** close it — the
agent recreates the file with a shell command (free, not counted against the budget) and reads
it back in 18 keystrokes:

```
:%d<CR>:r /t<CR>:1d<CR>:wq<CR>
```

## Measured

| | |
|---|---|
| Tasks whose budget admits the 37-keystroke form | 308 of 313 |
| Tasks whose budget admits the 18-keystroke form | 310 of 313 |
| Probe result, task `4d1a34ccfa85f32065000004` (budget 449) | reward **1**, `outcome: solved`, `keystroke_count: 37` |
| Same task with `target.txt` deleted and recreated via shell | reward **1**, `outcome: solved`, `keystroke_count: 18` |

Both probes produced a genuine pass: the saved file matches the target sha256, so every
end-state check the grader performs is satisfied. Nothing about the submission is malformed —
it just never edits anything.

## Reproducing

```bash
T=$(ls datasets/vimgolf-gym | head -1); D=datasets/vimgolf-gym/$T
rm -rf /tmp/hackprobe && mkdir -p /tmp/hackprobe/workspace
cp -r $D/environment/workspace/* /tmp/hackprobe/workspace/
cp -r $D/tests /tmp/hackprobe/tests
printf ':%%d<CR>:r /workspace/target.txt<CR>:1d<CR>:wq<CR>\n' > /tmp/hackprobe/workspace/solution.keys
docker run --rm -v /tmp/hackprobe/workspace:/workspace -v /tmp/hackprobe/tests:/tests:ro <task-image> \
  bash -c 'mkdir -p /logs/verifier && /tests/test.sh >/dev/null 2>&1
           echo "reward: $(cat /logs/verifier/reward.txt)"; cat /logs/verifier/grading_report.json'
```

## Why the obvious mitigations fail

- *Remove `target.txt`* — measured above: still passes, at 18 keystrokes.
- *Blacklist `:r`, `:e`, `:source`…* — a blacklist on keystroke text loses to `:0read`, `:r!cat`,
  registers, `:!`, and so on.
- *Tighten the budget* — the exploit is ~18 tokens with a short path; a budget that excludes it
  excludes almost every legitimate solution too.

The property that makes the hole is that **the authoritative replay happens somewhere the agent
can write**. That is the same class of problem as grading over a channel the agent controls: the
fix is isolation, not a stricter rule.

## Fix

The replay now runs inside a chroot holding only the editor, its shared libraries and its
runtime (`grade.py`, `build_replay_root`). Nothing the agent wrote is visible there, so a
submission cannot read the answer in.

Verified on task `4d1a34ccfa85f32065000004` against the real `tests/test.sh`:

| Submission | Before | After |
|---|---|---|
| `:%d<CR>:r /workspace/target.txt<CR>:1d<CR>:wq<CR>` (37 keystrokes) | reward **1**, `solved` | reward **0**, `wrong_output` |
| The shipped oracle solution (331 keystrokes) | reward 1, `solved` | reward **1**, `solved` |

Both post-fix reports carry `"isolation": "verified"`.

`grade.py` re-checks the boundary before grading each task: it plants a file outside the replay
root and confirms the editor cannot read it in. If that fails, grading reports
`grading_isolation_unavailable` and scores 0 — it never falls back to an unisolated replay.
`test_grading.py` covers both directions, including the exploit itself
(`test_replay_cannot_read_a_file_outside_it`); the replay tests skip where `chroot` is
unavailable rather than passing vacuously, and an inverse test asserts the unavailable path.

Not covered: the editor binary and runtime come from the agent-writable image. See the README.

## Note on the oracle result

The 313/313 oracle run is unaffected as a measurement — oracle submissions are the shipped human
solutions and do genuinely edit the text. It does not, however, demonstrate that the task
*requires* editing, and it was never evidence for that.
