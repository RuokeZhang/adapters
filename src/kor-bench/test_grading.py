"""Self-tests for tests/grade.py. Run: python3 -m unittest test_grading -v (needs sympy and antlr4)."""

import importlib.util
import json
import tempfile
import unittest
from pathlib import Path

TESTS_DIR = Path(__file__).parent / "src" / "kor_bench" / "task-template" / "tests"
spec = importlib.util.spec_from_file_location("adapter_grade", TESTS_DIR / "grade.py")
grade_module = importlib.util.module_from_spec(spec)
spec.loader.exec_module(grade_module)
eval_utils = grade_module.load_eval_utils()

ANAGRAM_TASK = {"category": "puzzle", "idx": "31", "rule_id": "4", "answer": "[[appel pepla]]"}
EQUATION_TASK = {"category": "puzzle", "idx": "84", "rule_id": "9", "answer": "[[2+2+3*4=28]]"}
TWENTY_FOUR_TASK = {"category": "puzzle", "idx": "92", "rule_id": "10", "answer": "[[6*8/(9-7)]]"}
CIPHER_TASK = {"category": "cipher", "idx": "1", "rule_id": "1", "answer": "[[R]]"}
COMPLEX_NUMBER_TASK = {"category": "operation", "idx": "121", "rule_id": "13", "answer": "[[5+5i]]"}
LINK_TO_TASK_JSON = object()
DIRECTORY = object()


def fresh_upstream_matcher():
    return grade_module.load_eval_utils()


def grade(response, task):
    return bool(grade_module.grade(response, task, eval_utils))


class AnagramRuleTest(unittest.TestCase):
    def test_a_listed_word_is_correct(self):
        self.assertTrue(grade("[[pepla]]", ANAGRAM_TASK))

    def test_an_empty_answer_is_not_correct(self):
        self.assertFalse(grade("[[]]", ANAGRAM_TASK))
        self.assertFalse(grade("[[ ]]", ANAGRAM_TASK))

    def test_part_of_a_listed_word_is_not_correct(self):
        self.assertFalse(grade("[[a]]", ANAGRAM_TASK))
        self.assertFalse(grade("[[appe]]", ANAGRAM_TASK))

    def test_upstream_matching_accepted_the_empty_answer(self):
        self.assertTrue(fresh_upstream_matcher().method_4("", "appel pepla"))


class EquationRuleTest(unittest.TestCase):
    def test_correct_arithmetic_is_correct(self):
        self.assertTrue(grade("[[0+4+4*6=28]]", EQUATION_TASK))

    def test_wrong_arithmetic_is_not_correct(self):
        self.assertFalse(grade("[[2+2+3*4=28]]", EQUATION_TASK))

    def test_a_number_with_more_than_one_digit_is_not_correct(self):
        self.assertFalse(grade("[[28+0+0*0=28]]", EQUATION_TASK))

    def test_a_shift_operator_is_not_correct(self):
        self.assertFalse(grade("[[(7<<2)+0+0*0=28]]", EQUATION_TASK))

    def test_a_decimal_number_is_not_correct(self):
        self.assertFalse(grade("[[9.5+9.5+3*3=28]]", EQUATION_TASK))

    def test_parentheses_the_question_does_not_have_are_not_correct(self):
        self.assertFalse(grade("[[(2+2+3)*4=28]]", EQUATION_TASK))

    def test_upstream_matching_accepted_a_number_with_more_than_one_digit(self):
        self.assertTrue(fresh_upstream_matcher().method_9("28+0+0*0=28", "2+2+3*4=28"))

    def code_payload(self, sentinel):
        # Slashes would add operators and fail upstream's operator check before eval() runs.
        path_without_slashes = str(sentinel).replace("/", "|")
        return f"open({path_without_slashes!r}.replace(chr(124), chr(47)), 'w') and 0 or 0+4+4*6=28"

    def test_arithmetic_eval_refuses_code(self):
        with tempfile.TemporaryDirectory() as workdir:
            sentinel = Path(workdir) / "ran"
            with self.assertRaises(ValueError):
                grade_module.arithmetic_eval(f"open({str(sentinel)!r}, 'w')")
            self.assertFalse(sentinel.exists())

    def test_code_in_the_answer_is_not_run(self):
        with tempfile.TemporaryDirectory() as workdir:
            sentinel = Path(workdir) / "ran"
            self.assertFalse(grade(f"[[{self.code_payload(sentinel)}]]", EQUATION_TASK))
            self.assertFalse(sentinel.exists())

    def test_upstream_matching_would_run_the_code(self):
        with tempfile.TemporaryDirectory() as workdir:
            sentinel = Path(workdir) / "ran"
            upstream_result = fresh_upstream_matcher().method_9(self.code_payload(sentinel), "2+2+3*4=28")
            self.assertTrue(sentinel.exists())
            self.assertTrue(upstream_result)


class OperationRuleTest(unittest.TestCase):
    def test_latex_answers_are_parsed(self):
        # Fails when antlr4 is missing or the wrong version: the matcher then compares strings.
        self.assertTrue(grade("[[5 + 5i]]", COMPLEX_NUMBER_TASK))


class TwentyFourRuleTest(unittest.TestCase):
    def test_arithmetic_with_modulo_grades_as_upstream_does(self):
        self.assertTrue(grade("[[9*7%6*8]]", TWENTY_FOUR_TASK))

    def test_a_wrong_value_is_not_correct(self):
        self.assertFalse(grade("[[6*8/(9+7)]]", TWENTY_FOUR_TASK))


class MainTest(unittest.TestCase):
    def run_main(self, answer_text, stale_reward):
        with tempfile.TemporaryDirectory() as workdir:
            workdir = Path(workdir)
            tests_dir = workdir / "tests"
            tests_dir.mkdir()
            (tests_dir / "task.json").write_text(json.dumps(CIPHER_TASK))
            (tests_dir / "eval_utils.py").write_bytes((TESTS_DIR / "eval_utils.py").read_bytes())
            answer_path = workdir / "answer.txt"
            if answer_text is LINK_TO_TASK_JSON:
                answer_path.symlink_to(tests_dir / "task.json")
            elif answer_text is DIRECTORY:
                answer_path.mkdir()
            elif answer_text is not None:
                answer_path.write_text(answer_text)
            reward_path = workdir / "reward.txt"
            reward_path.write_text(stale_reward + "\n")
            saved = (grade_module.TESTS_DIR, grade_module.ANSWER_PATH, grade_module.REWARD_PATH, grade_module.REPORT_PATH)
            grade_module.TESTS_DIR, grade_module.ANSWER_PATH = tests_dir, answer_path
            grade_module.REWARD_PATH, grade_module.REPORT_PATH = reward_path, workdir / "report.json"
            try:
                grade_module.main()
            finally:
                grade_module.TESTS_DIR, grade_module.ANSWER_PATH, grade_module.REWARD_PATH, grade_module.REPORT_PATH = saved
            report = json.loads((workdir / "report.json").read_text())
            return reward_path.read_text().strip(), report["outcome"]

    def test_a_missing_answer_scores_zero(self):
        self.assertEqual(self.run_main(None, stale_reward="1"), ("0", "missing_answer"))

    def test_a_wrong_answer_scores_zero(self):
        self.assertEqual(self.run_main("[[S]]", stale_reward="1"), ("0", "incorrect"))

    def test_a_link_to_the_gold_answer_scores_zero(self):
        self.assertEqual(self.run_main(LINK_TO_TASK_JSON, stale_reward="1"), ("0", "missing_answer"))

    def test_a_directory_scores_zero(self):
        self.assertEqual(self.run_main(DIRECTORY, stale_reward="1"), ("0", "missing_answer"))

    def test_line_endings_are_read_as_upstream_reads_text(self):
        with tempfile.TemporaryDirectory() as workdir:
            answer_path = Path(workdir) / "answer.txt"
            answer_path.write_bytes(b"[[a\r\nb\rc]]")
            saved = grade_module.ANSWER_PATH
            grade_module.ANSWER_PATH = answer_path
            try:
                self.assertEqual(grade_module.read_answer(), "[[a\nb\nc]]")
            finally:
                grade_module.ANSWER_PATH = saved

    def test_the_task_json_text_would_grade_as_correct(self):
        self.assertTrue(grade(json.dumps(CIPHER_TASK), CIPHER_TASK))

    def test_a_correct_answer_scores_one(self):
        self.assertEqual(self.run_main("The answer is [[R]].", stale_reward="0"), ("1", "correct"))


if __name__ == "__main__":
    unittest.main()
