"""Verify one Harbor oracle job task by task against the dataset it ran on.

Usage: <harbor's python> verify-job.py <job-dir> <dataset-dir> <expected-grade-sha256> <expected-task-count> > per-task.json 2> verify.log
Reads each trial's own result.json (the reward Harbor recorded), reward files and grading report,
and the job's result.json, rather than the progress bar. Runs under Harbor's interpreter so each
task's content checksum is recomputed with Harbor's own Task class. Exits non-zero if any check fails.
"""
import hashlib
import json
import pathlib
import sys
import warnings

from harbor.models.task.task import Task

warnings.simplefilter("ignore", DeprecationWarning)

job = pathlib.Path(sys.argv[1])
dataset = pathlib.Path(sys.argv[2])
expected_grade_sha256 = sys.argv[3]
expected_task_count = int(sys.argv[4])

task_dirs = sorted(path for path in dataset.iterdir() if path.is_dir())
task_records = {
    f"kor-bench/{path.name}": json.loads((path / "tests" / "task.json").read_text()) for path in task_dirs
}
task_checksums = {f"kor-bench/{path.name}": Task(path).checksum for path in task_dirs}
dataset_grade_hashes = {hashlib.sha256((path / "tests" / "grade.py").read_bytes()).hexdigest() for path in task_dirs}

rows = []
for trial in sorted(path for path in job.iterdir() if path.is_dir()):
    result = json.loads((trial / "result.json").read_text())
    reward_file = trial / "verifier" / "reward.txt"
    report_file = trial / "verifier" / "grading_report.json"
    report = json.loads(report_file.read_text()) if report_file.is_file() else {}
    verifier_result = result.get("verifier_result") or {}
    rows.append(
        {
            "trial": trial.name,
            "task_name": result.get("task_name"),
            "trial_name": result.get("trial_name"),
            "job_id": (result.get("config") or {}).get("job_id"),
            "source": result.get("source"),
            "task_checksum": result.get("task_checksum"),
            "reward_valid": result.get("reward_valid"),
            "agent": (result.get("agent_info") or {}).get("name"),
            "finished_at": result.get("finished_at"),
            "recorded_rewards": verifier_result.get("rewards"),
            "reward_file": reward_file.read_text().strip() if reward_file.is_file() else None,
            "reward_json_present": (trial / "verifier" / "reward.json").exists(),
            "report": report,
            "exception": result.get("exception_info"),
        }
    )
job_result = json.loads((job / "result.json").read_text())
stats = job_result["stats"]
evals = stats.get("evals", {})
oracle_eval = evals.get("oracle__kor-bench", {})
trial_names = {row["trial"] for row in rows}

print(json.dumps(rows, indent=2))


def report_matches_task(row):
    task = task_records.get(row["task_name"])
    if task is None:
        return False
    report = row["report"]
    return (report.get("category"), report.get("idx"), report.get("rule_id")) == (
        task["category"],
        task["idx"],
        task["rule_id"],
    )


def recorded_reward_is_one(row):
    rewards = row["recorded_rewards"]
    return rewards == {"reward": 1.0} and type(rewards["reward"]) is float


def report_identity(row):
    report = row["report"]
    return (report.get("category"), report.get("idx"), report.get("rule_id"))


log = sys.stderr
names = [row["task_name"] for row in rows]
checks = [
    ("dataset has the expected task count", len(task_records) == expected_task_count, f"{len(task_records)} tasks, expected {expected_task_count}"),
    ("trial task names equal the dataset's, no duplicates", sorted(names, key=str) == sorted(task_records), f"{len(rows)} trials, {len(set(names))} distinct"),
    (
        "every trial belongs to this job: its dir, trial_name, job_id and source agree",
        all(row["trial_name"] == row["trial"] and row["job_id"] == job_result.get("id") and row["source"] == "kor-bench" for row in rows),
        f"job id {job_result.get('id')}",
    ),
    ("every trial's task checksum equals Harbor's checksum of the dataset task", all(task_checksums.get(row["task_name"]) == row["task_checksum"] for row in rows), f"{sum(task_checksums.get(row['task_name']) == row['task_checksum'] for row in rows)} match"),
    ("every trial ran the oracle agent", all(row["agent"] == "oracle" for row in rows), f"{sum(row['agent'] == 'oracle' for row in rows)} oracle"),
    ("every trial finished", all(row["finished_at"] for row in rows), f"{sum(bool(row['finished_at']) for row in rows)} finished"),
    ("Harbor recorded reward 1.0 (a float) for every trial", all(recorded_reward_is_one(row) for row in rows), f"{sum(recorded_reward_is_one(row) for row in rows)} recorded 1.0"),
    ("Harbor marked every trial's reward valid", all(row["reward_valid"] is True for row in rows), f"{sum(row['reward_valid'] is True for row in rows)} valid"),
    ("every reward.txt is 1", all(row["reward_file"] == "1" for row in rows), f"{sum(row['reward_file'] == '1' for row in rows)} files with 1"),
    ("no trial has a reward.json", not any(row["reward_json_present"] for row in rows), f"{sum(row['reward_json_present'] for row in rows)} present"),
    ("every outcome is correct", all(row["report"].get("outcome") == "correct" for row in rows), f"{sum(row['report'].get('outcome') == 'correct' for row in rows)} correct"),
    ("every report's category, idx and rule_id equal its task.json", all(report_matches_task(row) for row in rows), f"{sum(report_matches_task(row) for row in rows)} match"),
    ("the reports name as many distinct questions as there are tasks", len({report_identity(row) for row in rows}) == expected_task_count, f"{len({report_identity(row) for row in rows})} distinct"),
    ("no trial has an exception", all(row["exception"] is None for row in rows), f"{sum(row['exception'] is not None for row in rows)} with exceptions"),
    (
        "job finished with every trial completed, none errored, pending, running or cancelled",
        job_result.get("finished_at") is not None
        and job_result.get("n_total_trials") == expected_task_count
        and stats["n_completed_trials"] == expected_task_count
        and stats["n_errored_trials"] == 0
        and stats.get("n_pending_trials") == 0
        and stats.get("n_running_trials") == 0
        and stats.get("n_cancelled_trials") == 0,
        f"total {job_result.get('n_total_trials')} completed {stats['n_completed_trials']} errored {stats['n_errored_trials']}",
    ),
    (
        "job's only eval is the oracle on kor-bench: mean 1, every trial in the 1.0 bucket, no errors",
        list(evals) == ["oracle__kor-bench"]
        and oracle_eval.get("n_trials") == expected_task_count
        and oracle_eval.get("metrics") == [{"mean": 1.0}]
        and oracle_eval.get("n_errors") == 0
        and oracle_eval.get("exception_stats") == {}
        and list(oracle_eval.get("reward_stats", {})) == ["reward"]
        and list(oracle_eval["reward_stats"]["reward"]) == ["1.0"]
        and set(oracle_eval["reward_stats"]["reward"]["1.0"]) == trial_names
        and len(oracle_eval["reward_stats"]["reward"]["1.0"]) == len(trial_names),
        json.dumps({name: {"n_trials": value.get("n_trials"), "metrics": value.get("metrics")} for name, value in evals.items()}),
    ),
    ("dataset carries exactly the expected grade.py", dataset_grade_hashes == {expected_grade_sha256}, " ".join(sorted(dataset_grade_hashes))),
]
print(f"ASSERTIONS_DECLARED {len(checks)}", file=log)
failed = 0
for label, passed, detail in checks:
    print(f"{'PASS' if passed else 'FAIL'} {label}: {detail}", file=log)
    failed += 0 if passed else 1
print(f"ASSERTIONS_FAILED {failed}", file=log)
sys.exit(1 if failed else 0)
