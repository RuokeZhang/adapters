#!/usr/bin/env python3
"""Grade /workspace/answer.txt with upstream's own answer matching (eval_utils.py, unmodified).

Three upstream behaviours are replaced before grading, each closing a way to score without solving
the question (README, "Differences from upstream"):

- Puzzle rules 9 and 10 pass the response to Python's eval(). Here eval() only runs expressions
  made of digits, whitespace, parentheses, dots and operator symbols, which cannot call anything.
- Puzzle rule 9 did not check that each "?" was filled with one digit, so "28+0+0*0" passed for a
  target of 28. Here every number on the left side must be a single digit, and the left side may
  use only digits, whitespace, parentheses and + - * /, so "9.5+9.5+3*3" and "(7<<2)+0+0*0" fail.
- Puzzle rule 4 accepted any response whose letters appear somewhere in the answer string, so
  "[[]]" or a single letter scored. Here the response must be one of the listed words.

The answer file is read only if it is a regular file, not through a symlink: /tests/task.json holds
the gold answer at verification, and a link to it would otherwise grade as a correct answer.
eval_utils.py is executed from its source by path, so a module or cached bytecode the agent left
in /tests is never imported (test.sh also runs this script with python3 -I).
"""

import builtins
import json
import os
import re
import stat
import sys
import types
from pathlib import Path

TESTS_DIR = Path(__file__).resolve().parent
ANSWER_PATH = Path("/workspace/answer.txt")
REWARD_PATH = Path("/logs/verifier/reward.txt")
REPORT_PATH = Path("/logs/verifier/grading_report.json")

PLAIN_ARITHMETIC = re.compile(r"[0-9\s().+\-*/%~&|^<>!=]*")
RULE_9_LEFT_SIDE = re.compile(r"[0-9\s()+\-*/]*")


def load_eval_utils():
    # eval_utils imports utils.common for the mixed split only; this adapter does not use it.
    common = types.ModuleType("utils.common")
    common.read_json_or_jsonl_with_idx = None
    utils = types.ModuleType("utils")
    utils.common = common
    sys.modules["utils"] = utils
    sys.modules["utils.common"] = common
    eval_utils_path = TESTS_DIR / "eval_utils.py"
    eval_utils = types.ModuleType("eval_utils")
    eval_utils.__file__ = str(eval_utils_path)
    exec(compile(eval_utils_path.read_text(), str(eval_utils_path), "exec"), eval_utils.__dict__)
    return eval_utils


def arithmetic_eval(expression):
    if not PLAIN_ARITHMETIC.fullmatch(expression):
        raise ValueError("not plain arithmetic")
    return builtins.eval(expression, {"__builtins__": {}}, {})


def single_digit_equation(response_text, answer, eval_utils):
    left_side = response_text.replace("×", "*").replace("−", "-").split("=")[0]
    if not RULE_9_LEFT_SIDE.fullmatch(left_side):
        return False
    if any(len(number) > 1 for number in re.findall(r"\d+", left_side)):
        return False
    return eval_utils.method_9(response_text, answer)


def one_listed_word(response_text, answer):
    response_word = re.sub(r"[^A-Za-z]", "", response_text).lower()
    listed_words = {re.sub(r"[^A-Za-z]", "", word).lower() for word in answer.split()}
    return bool(response_word) and response_word in listed_words


def read_answer():
    try:
        descriptor = os.open(ANSWER_PATH, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    except OSError:
        return None
    try:
        if not stat.S_ISREG(os.fstat(descriptor).st_mode):
            return None
        with open(descriptor, errors="replace", closefd=False) as answer_file:
            return answer_file.read()
    finally:
        os.close(descriptor)


def grade(response, task, eval_utils):
    eval_utils.eval = arithmetic_eval
    eval_utils.question_methods["4"] = one_listed_word
    eval_utils.question_methods["9"] = lambda response_text, answer: single_digit_equation(
        response_text, answer, eval_utils
    )
    return eval_utils.evaluate_response_vs_answer(
        response, task["answer"], task["category"], task["rule_id"], task["idx"]
    )


def main():
    task = json.loads((TESTS_DIR / "task.json").read_text())
    report = {"category": task["category"], "idx": task["idx"], "rule_id": task["rule_id"]}

    response = read_answer()
    if response is None:
        report["outcome"] = "missing_answer"
        is_correct = False
    else:
        is_correct = bool(grade(response, task, load_eval_utils()))
        report["outcome"] = "correct" if is_correct else "incorrect"

    REPORT_PATH.write_text(json.dumps(report, indent=2) + "\n")
    REWARD_PATH.write_text("1\n" if is_correct else "0\n")
    print(json.dumps(report))
    return 0


if __name__ == "__main__":
    sys.exit(main())
