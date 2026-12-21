"""Grade every zero-shot puzzle response upstream ships with upstream's matcher and with this adapter's grade.py.

Usage: python3 shipped_vs_grader.py <upstream-checkout-with-results> <grade.py>
Only the puzzle category is compared, because every replacement in grade.py is a puzzle matcher
(rules 4, 9 and 10). Also grades with only the eval() replacement, to measure it on its own.
Exits non-zero if the response files are not all there or the counts differ from the README's.
"""
import builtins
import collections
import hashlib
import importlib.util
import json
import sys
from pathlib import Path

EXPECTED_FILES = 37
EXPECTED_RESPONSES_PER_FILE = 250
EXPECTED_PUZZLE_QUESTIONS = 250
README_COUNTS = {"changed": 15, "changed rule4 True->False": 12, "changed rule9 True->False": 3, "models_with_a_change": 10, "max_changed_per_model": 3, "changed_by_eval_replacement_alone": 0}

upstream_dir, grade_path = Path(sys.argv[1]), Path(sys.argv[2])
spec = importlib.util.spec_from_file_location("adapter_grade", grade_path)
adapter_grade = importlib.util.module_from_spec(spec)
spec.loader.exec_module(adapter_grade)
eval_utils = adapter_grade.load_eval_utils()
upstream_methods = dict(eval_utils.question_methods)


def upstream_grade(response, task, eval_function=builtins.eval):
    eval_utils.eval = eval_function
    eval_utils.question_methods.clear()
    eval_utils.question_methods.update(upstream_methods)
    return bool(
        eval_utils.evaluate_response_vs_answer(response, task["answer"], "puzzle", task["rule_id"], task["idx"])
    )


gold = {}
gold_lines = 0
for line in open(upstream_dir / "data/puzzle/sample.jsonl"):
    row = json.loads(line)
    gold_lines += 1
    gold[row["idx"]] = {"category": "puzzle", "idx": row["idx"], "rule_id": row["rule_id"], "answer": row["answer"]}

files = sorted(upstream_dir.glob("results/0923_main/*_puzzle_zero-shot.jsonl"))
print("ASSERTIONS_DECLARED 6")
print(f"grade_sha256 {hashlib.sha256(grade_path.read_bytes()).hexdigest()}")
print("files", len(files))

per_model = collections.Counter()
questions_per_model = collections.defaultdict(set)
non_string = 0
changed = []
changed_by_eval_alone = 0
for path in files:
    model = path.name.split("_puzzle_")[0]
    for line in open(path):
        record = json.loads(line)
        response = record.get("response")
        if not isinstance(response, str):
            non_string += 1
            continue
        per_model[model] += 1
        questions_per_model[model].add(record["idx"])
        task = gold[record["idx"]]
        before = upstream_grade(response, task)
        changed_by_eval_alone += before != upstream_grade(response, task, adapter_grade.arithmetic_eval)
        after = bool(adapter_grade.grade(response, task, eval_utils))
        if before != after:
            inner = eval_utils.extract_inner_text_from_brackets(response)
            changed.append((model, task["idx"], task["rule_id"], before, after, task["answer"][:40], inner[:40]))

print("graded", sum(per_model.values()))
print("non_string_responses", non_string)
print("changed", len(changed))
for (rule_id, before, after), count in sorted(collections.Counter((row[2], row[3], row[4]) for row in changed).items()):
    print(f"changed rule{rule_id} {before}->{after} {count}")
changed_per_model = collections.Counter(row[0] for row in changed)
print("models_with_a_change", len(changed_per_model))
print("max_changed_per_model", max(changed_per_model.values(), default=0))
print("changed_by_eval_replacement_alone", changed_by_eval_alone)
for row in changed:
    print("  ", row)

failures = []
if gold_lines != EXPECTED_PUZZLE_QUESTIONS or len(gold) != EXPECTED_PUZZLE_QUESTIONS:
    failures.append(f"{gold_lines} gold lines with {len(gold)} distinct ids, expected {EXPECTED_PUZZLE_QUESTIONS} of each")
if len(files) != EXPECTED_FILES:
    failures.append(f"{len(files)} response files, expected {EXPECTED_FILES}")
if len(per_model) != EXPECTED_FILES or set(per_model.values()) != {EXPECTED_RESPONSES_PER_FILE}:
    failures.append(f"responses per model {sorted(set(per_model.values()))}, expected {EXPECTED_RESPONSES_PER_FILE} each")
if any(questions != set(gold) for questions in questions_per_model.values()):
    failures.append("some model's responses do not cover each of the 250 puzzle questions exactly once")
measured = {"changed": len(changed), "models_with_a_change": len(changed_per_model), "max_changed_per_model": max(changed_per_model.values(), default=0), "changed_by_eval_replacement_alone": changed_by_eval_alone}
for (rule_id, before, after), count in collections.Counter((row[2], row[3], row[4]) for row in changed).items():
    measured[f"changed rule{rule_id} {before}->{after}"] = count
if measured != README_COUNTS:
    failures.append(f"counts {measured} differ from the README's {README_COUNTS}")
if non_string:
    failures.append(f"{non_string} responses were not strings and were not graded")
print(f"ASSERTIONS_FAILED {len(failures)}")
for failure in failures:
    print(f"FAIL {failure}")
sys.exit(1 if failures else 0)
