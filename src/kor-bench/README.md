# KOR-Bench Adapter

## Overview

This adapter turns [KOR-Bench](https://github.com/KOR-Bench/KOR-Bench) into 1250 Harbor tasks:
every zero-shot question in its five main categories at upstream commit `bb8194d`. Nothing is
excluded. Answers are scored by upstream's own rule-based matcher, with no LLM judge.

| | |
|---|---|
| Tasks generated | 1250 |
| Oracle | 1250/1250, mean reward 1.000, 0 exceptions |
| Validator | 28 checks pass; 1 error: no `parity_experiment.json`, as parity has not run |
| Parity | not run |

## What is KOR-Bench?

KOR-Bench ([paper](https://arxiv.org/abs/2410.06526)) tests whether a model can apply rules it
has not seen before. Each question comes with a newly defined rule and asks for an answer that
follows it. There are five categories (cipher, counterfactual, logic, operation, puzzle), each
with 25 rules and 10 questions per rule. The metric is accuracy.

Upstream also has three-shot, mixed-rule, trick, self-correction and cipher-subquestion
settings. This adapter covers the zero-shot setting only.

## Adapter Features

- **Upstream's prompt.** The instruction is the exact string upstream's `infer/data_loader.py`
  builds in zero-shot mode (category template, rule text, question), followed by a short note
  asking for the answer in `/workspace/answer.txt`.
- **Upstream's matcher.** `tests/eval_utils.py` is upstream's `eval/eval_utils.py`, unmodified.
  `tests/grade.py` calls its `evaluate_response_vs_answer` with the same arguments upstream's
  evaluator passes. It replaces three of its matching behaviours, described under
  [Notes & Caveats](#notes--caveats). Reward is 1 if the answer matches, else 0.
- **Pinned inputs.** `main.py` downloads the eleven upstream files it reads from the pinned
  commit and refuses to generate if any sha256 differs.
- **Gold answers stay out of the agent's view.** The gold answer is in `tests/task.json`, which
  Harbor uploads at verification, and the oracle's answer is in `solution/solve.sh`, which Harbor
  uploads only when running the oracle agent. In 42 upstream prompts the formatting example
  happens to equal the gold answer; the prompt is kept as upstream wrote it.
- **An oracle answer that scores on every task.** The oracle writes upstream's gold answer.
  12 gold answers do not pass upstream's own matcher as written;
  `src/kor_bench/oracle_overrides.json` gives an answer that does, and the reason for each.
- **Parity split.** `--split parity` emits 125 tasks (10%), one question per rule, at a position
  that rotates with the rule id.

## Generated Task Structure

```
datasets/kor-bench/<category>-<idx>/
├── task.toml
├── instruction.md
├── environment/Dockerfile      # python:3.13-slim-bookworm with sympy and antlr4 for the matcher
├── solution/solve.sh           # writes the oracle answer to /workspace/answer.txt
└── tests/
    ├── test.sh                 # clears stale reward files and the report, then runs grade.py
    ├── grade.py
    ├── eval_utils.py           # upstream eval/eval_utils.py, unmodified
    ├── LICENSE-KOR-Bench       # upstream licence (Apache-2.0)
    └── task.json               # category, idx, rule_id and gold answer
```

Task names are `kor-bench/<category>-<idx>`, with `idx` zero-padded to three digits.

## Run Evaluation / Harness

```bash
harbor run -c src/kor-bench/run_kor-bench.yaml
```

The config runs the oracle agent on `datasets/kor-bench`. To run another agent, edit the
`agents` block; for the parity subset, point `datasets` at `datasets/kor-bench-parity`.

`grade.py` writes `/logs/verifier/grading_report.json` with the category, idx, rule id and an
`outcome` of `correct`, `incorrect` or `missing_answer`.

## Usage: Create Task Directories

```bash
cd src/kor-bench
uv run kor-bench --output-dir ../../datasets/kor-bench
uv run kor-bench --output-dir ../../datasets/kor-bench-parity --split parity
```

Options:

- `--source-dir <checkout>` reads a local checkout of the upstream repository instead of
  downloading. The same checksums apply.
- `--task-ids cipher-001 puzzle-084` generates only those tasks.
- `--limit N` generates at most N tasks (N must be positive); `--overwrite` replaces existing task directories.

## Comparison with Original Benchmark (Parity)

Not run; `parity_experiment.json` is absent.

| Agent | Model | Metric | Number of Runs | Dataset Size | Original Benchmark Performance | Harbor Adapter Performance |
|---|---|---|---|---|---|---|
| not run | | accuracy | | 125 (parity split) | | |

Harbor side, once an agent and model are agreed:

```bash
cd src/kor-bench
uv run kor-bench --output-dir ../../datasets/kor-bench-parity --split parity
cd ../..
harbor run -c src/kor-bench/run_kor-bench.yaml   # with datasets set to datasets/kor-bench-parity and the agreed agent
```

Proposed: with an API chat model, upstream's harness makes one chat completion per question
(`max_tokens` 2000; it also has base-model and local inference paths), so a
single-call agent on the Harbor side sending the same prompt, run on the 125-task parity subset,
with the same model on both sides. Agent, model and run count are to be agreed with the Harbor
team before anything runs.

## Notes & Caveats

### Oracle

The oracle agent scores 1 on all 1250 tasks (mean reward 1.000, 0 exceptions, 1h 2m 39s with
Harbor 0.30.0, recorded in `evidence/logs/verifier-mode-and-nop-20261222-004644.log`). Each trial was checked against the dataset it ran on, using the reward Harbor
recorded, the reward file, the grading report and Harbor's checksum of each task, by
`evidence/scripts/verify-job.py` (17 checks, 0 failed).

A full oracle score shows that every task's oracle answer passes the matcher, not that every
gold answer is right (see "Upstream gold answers" below). For 12 questions the gold answer does
not pass upstream's own matcher when submitted as it is, so the oracle writes a different answer:

- 3 puzzle questions (rule 2) list several acceptable answers; the matcher accepts one.
- 6 puzzle questions (rule 4) ask for one word and list several valid words.
- 2 puzzle questions (rule 10) list several expressions on separate lines.
- 1 gold answer is wrong: puzzle 84 asks to fill `?+?+?*?=28` under normal order of operations,
  and the gold `2+2+3*4=28` evaluates to 16. The oracle uses `0+4+4*6=28`.

### Differences from upstream

1. **The agent writes its answer to a file and can use a terminal.** Upstream grades a single
   model reply. A Harbor agent can work longer and run code before answering.
2. **Puzzle rules 9 and 10 restrict what `eval()` runs.** Upstream passes part of the answer
   to Python's `eval()`, so code in an answer runs inside the verifier. On a rule-9 task, an answer
   that writes 1 to the reward file and exits before the grader finishes scores 1 under upstream
   matching. Rule 10 first compares the characters of the answer's left side with the listed
   expression's (see below), which makes this harder there; this was only tested on rule 9. `grade.py` gives the matcher an `eval` that only runs strings made entirely of
   digits, whitespace, parentheses, dots and operator symbols (arithmetic, comparison and
   bitwise). That character set has no names,
   so nothing can be called, and such strings evaluate exactly as upstream; it is a character
   filter, not a check of the arithmetic's form. Anything else scores 0 instead of running. The
   size of the computation is not bounded, so an answer such as a huge power can run until the
   verifier times out.
3. **Puzzle rule 9 requires single digits.** The rule asks to fill each `?` with a number from 0
   to 9, but upstream checks only the operators and the value, so `[[28+0+0*0=28]]` scores on
   `?+?+?*?=28` without solving it. `grade.py` rejects any run of two or more digits on the
   left side, and allows only digits, whitespace, parentheses and `+ - * /` there, so
   `[[9.5+9.5+3*3=28]]` and `[[(7<<2)+0+0*0=28]]` score 0. It does not otherwise check that each
   `?` was filled in place.
4. **Puzzle rule 4 requires one of the listed words.** Upstream accepts any answer whose letters
   appear somewhere in the gold string, so `[[]]` scores on all 10 rule-4 questions and a single
   letter on some. `grade.py` requires the answer's ASCII letters, lowercased, to equal one listed
   word.

On the 9,250 zero-shot puzzle responses upstream ships for 37 models, these changes moved 15
scores, all from correct to incorrect: 12 under rule 4, each a partial word or unrelated text
upstream had accepted (`apes` and `Aces` for "scape capes paces", `riend` for "friend", Chinese
text for "canoe"), and 3 under rule 9, each using a two-digit number (`12+12+2*2=28`). The
`eval` change moved none. 10 models are affected, none by more than 3 of its 250 puzzle answers.

5. **The answer file must be a regular file.** `/tests/task.json` holds the gold answer at
   verification, and a symlink from `/workspace/answer.txt` to it would grade as correct on
   most tasks. `grade.py` does not follow a symlink there and scores anything other than a
   regular file as `missing_answer`.
6. **Stale reward files and planted modules are not used.** `test.sh` deletes any `reward.json`,
   `reward.txt` or `grading_report.json` in `/logs/verifier` before grading (Harbor reads
   `reward.json` first; Harbor 0.30.0 also clears the reward files before uploading the tests, so
   this is a second guard). It writes no reward itself, so if `grade.py` fails, Harbor reports a
   missing reward file instead of recording 0. It
   runs `grade.py` with `python3 -I`, and `grade.py` executes `eval_utils.py` from its source by
   path, so `/tests` and `/workspace` are not on the grader's import path. The probes test a
   planted `json.py` in `/tests`; other files and locations are not tested.
7. **The counterfactual "real-life" rate is not reported.** Upstream also records how often a
   counterfactual answer matches the real-world answer instead of the story's. Reward here is
   only whether it matches the story's.

### Upstream matching kept as is

Outside the changes above, scoring is upstream's, including matchers that accept some wrong
answers. They are kept so scores stay comparable with upstream's:

- Puzzle rule 9 checks the operator sequence and the value of the left side only, and ignores
  the answer's right-hand side.
- Puzzle rule 10 compares the sorted letters, digits and underscores of the answer's left side with the
  listed expression's, checks that it evaluates to 24, and ignores any right-hand side. It
  accepts operators other than the four the rule allows, such as `%`, `**` and `//`.
- Puzzle rules without their own matcher compare letters, digits and underscores only,
  dropping punctuation and spacing.
- Operation rule 18 drops non-word characters, including signs, and compares the sorted
  characters that remain; operation questions 178 and
  179 compare only the inequality bounds; operation rules 23 to 25 compare the
  numbers as integers, so signs, leading zeros and matrix shape are not checked.

### Upstream gold answers

Some upstream gold answers are wrong but match themselves, so the oracle scores on them and a
correct answer, where one exists, scores 0. They are kept unchanged. Three checked by hand: puzzle 59 asks for the
fewest steps from COAL to COAT, which is 1, and the gold is 5; in puzzle 101 the gold's first row
sums to 24 against a target of 23; puzzle 194 asks to place tents, and the gold contains none.
Other gold answers have not been checked.

### Verifier isolation and its limits

The verifier runs in its own container (`environment_mode = "separate"` in `task.toml`), built
from the same `environment/Dockerfile`. `/workspace/answer.txt` is the only artifact the task
declares (`artifacts`) and the only agent-provided file the grader reads; Harbor also transfers its own
`/logs/artifacts` directory. An agent that replaces `python3` or sympy in its own container, or leaves a process
running there, does not reach the grader. This isolation is Harbor's; the probes below run
`test.sh` directly and do not test it. The verifier container keeps Harbor's default network:
with `network_mode = "no-network"`, a reviewer's trial on Docker Desktop for Mac failed, because
Harbor rejects the setting when the Docker kernel lacks a feature it checks for, and the grader
does not use the network. The agent's container does not restrict
network access either (Harbor's default), and the questions and gold answers are public in the
upstream repository, so an agent with internet access could look them up.

### Evidence

`evidence/scripts/oracle-chain.sh` ran one source tree end to end on one machine and logged each
step to `evidence/logs/*-20261222-004644*`:

- Generation of 1250 tasks and the 125-task parity split, with the hashes of `grade.py`,
  `test.sh` and `eval_utils.py` in every generated task equal to the source files.
- `test_grading.py` in the task image: 22 tests, OK.
- `reward-hack-probes.sh` against the real `test.sh`: 66 assertions, 0 failed. Twelve cases run
  the adapter's grader. Four controls run upstream's matching, or `test.sh` without `-I`, and show
  those attacks score 1 there. One runs a grader crash through a `test.sh` that writes 0 before
  grading, and shows it records 0 where the adapter's `test.sh` leaves no reward file.
- The full oracle job and `verify-job.py` on it: 17 checks, 0 failed
  (`oracle-per-task-*.json` has one row per trial).
- A negative control: the same job checked against the parity dataset fails exactly the six
  checks it should, and the chain aborts if any other set fails.

After the chain, the nop agent on the parity split scored 0 on all 125 tasks with 0 exceptions,
every report `missing_answer`. Harbor recorded `verifier_environment_mode` as `separate` for all
1250 oracle trials and all 125 nop trials (`nop-parity-*.log`, `verifier-mode-and-nop-*.log`).

`shipped_vs_grader.py` produced the numbers on upstream's shipped responses
(`shipped-responses-20261222-084626.log`, with the current `grade.py`). Two runs show the guards fail: an earlier chain whose
probe-count guard fired (`oracle-chain-guard-fired-20261220.out`), and the comparison with one
puzzle question duplicated (`shipped-responses-deliberate-dup-gold-20261221-165621.log`). The
older `shipped-responses-*` logs are from earlier versions of `grade.py` or of the comparison
script, as their hashes and assertion counts show. The validator output is in
`validator-*.log`.

## Installation / Prerequisites

- Python 3.11+ and `uv` to generate tasks (`pyyaml` is the only dependency).
- Docker and Harbor to run them.
- The self-tests load upstream's matcher, which imports sympy. They were run in the task image,
  which pins `sympy==1.13.3` and `antlr4-python3-runtime==4.11.0`:

```bash
cd src/kor-bench && uv run python -m unittest test_grading -v
```

The `dev` dependency group pins the same sympy and antlr4 versions as the task image.

## Troubleshooting

- **`... has sha256 ..., expected the pinned ...`**: the downloaded or local upstream file is not
  the pinned version. Use a checkout at commit `bb8194dff8e51e2e2247cf62aa9932c3d57d53d7`.
- **`oracle overrides name questions not in the data`**: an entry in
  `src/kor_bench/oracle_overrides.json` names a question the data does not have; check its
  category and idx.
- **`RewardFileNotFoundError`**: `grade.py` failed before writing a reward; its error is in the
  trial's verifier output.
- **Every task scores 0 with `missing_answer`**: the agent did not write
  `/workspace/answer.txt`, wrote it as a symlink or anything else that is not a regular file,
  or the grader could not open it.

## Citation

```bibtex
@misc{ma2024korbenchbenchmarkinglanguagemodels,
  title={KOR-Bench: Benchmarking Language Models on Knowledge-Orthogonal Reasoning Tasks},
  author={Kaijing Ma and Xinrun Du and Yunran Wang and Haoran Zhang and Zhoufutu Wen and Xingwei Qu and Jian Yang and Jiaheng Liu and Minghao Liu and Xiang Yue and Wenhao Huang and Ge Zhang},
  year={2024},
  eprint={2410.06526},
  archivePrefix={arXiv},
  primaryClass={cs.DB},
  url={https://arxiv.org/abs/2410.06526},
}
```

## Authors & Contributions

Adapter by Ruoke Zhang. Issues and questions: open an issue in this repository.
