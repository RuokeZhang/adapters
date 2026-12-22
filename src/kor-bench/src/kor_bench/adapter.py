#!/usr/bin/env python3
"""Convert the pinned upstream KOR-Bench data into Harbor task directories."""

import json
import logging
import re
import shutil
from pathlib import Path

import yaml

logger = logging.getLogger(__name__)

TASK_ORGANIZATION = "kor-bench"
CATEGORIES = ("cipher", "counterfactual", "logic", "operation", "puzzle")
QUESTIONS_PER_RULE = 10


class KorBenchAdapter:
    """Generates one Harbor task per zero-shot question in the five main categories."""

    def __init__(self, output_dir, source_dir, overwrite=False, limit=None, task_ids=None, split="full"):
        self.output_dir = Path(output_dir)
        self.source_dir = Path(source_dir)
        self.package_dir = Path(__file__).parent
        self.template_dir = self.package_dir / "task-template"
        self.overwrite = overwrite
        self.limit = limit
        self.task_ids = set(task_ids) if task_ids else None
        self.split = split

        if limit is not None and limit <= 0:
            raise ValueError(f"limit must be positive, got {limit}")
        if split not in ("full", "parity"):
            raise ValueError(f"split must be 'full' or 'parity', got '{split}'")

    def load_questions(self):
        prompt_templates = yaml.safe_load((self.source_dir / "config/prompt/zero-shot.yaml").read_text())
        overrides = json.loads((self.package_dir / "oracle_overrides.json").read_text())["overrides"]
        questions = []
        for category in CATEGORIES:
            data_dir = self.source_dir / "data" / category
            rules = {}
            for line in (data_dir / "rule.jsonl").read_text().splitlines():
                rule = json.loads(line)
                rules[rule["idx"]] = rule["rule_content"]
            template = prompt_templates[f"{category}_prompt_format"][0]
            for line in (data_dir / "sample.jsonl").read_text().splitlines():
                sample = json.loads(line)
                task_id = f"{category}-{int(sample['idx']):03d}"
                override = overrides.get(f"{category}-{sample['idx']}")
                questions.append(
                    {
                        "task_id": task_id,
                        "category": category,
                        "idx": sample["idx"],
                        "rule_id": sample["rule_id"],
                        "answer": sample["answer"],
                        # Same formatting call as upstream's infer/data_loader.py, zero-shot mode.
                        "prompt": template.format(rules[sample["rule_id"]], sample["question"]),
                        "oracle_response": override["response"] if override else sample["answer"],
                    }
                )
        unused = set(overrides) - {f"{q['category']}-{q['idx']}" for q in questions}
        if unused:
            raise ValueError(f"oracle overrides name questions not in the data: {sorted(unused)}")
        return questions

    def select(self, questions):
        if self.split == "parity":
            # One question per rule, at a position that rotates with the rule id: 125 tasks.
            questions = [
                question
                for question in questions
                if (int(question["idx"]) - 1) % QUESTIONS_PER_RULE
                == (int(question["rule_id"]) - 1) % QUESTIONS_PER_RULE
            ]
        if self.task_ids is not None:
            questions = [
                question
                for question in questions
                if question["task_id"] in self.task_ids or self.task_name_for(question) in self.task_ids
            ]
        if self.limit is not None:
            questions = questions[: self.limit]
        return questions

    def task_name_for(self, question):
        return f"{TASK_ORGANIZATION}/{question['task_id']}"

    def _render(self, template_path, replacements):
        # Single pass: substituted text comes from the data and could contain a placeholder.
        pattern = re.compile("|".join(re.escape(key) for key in replacements))
        return pattern.sub(lambda match: replacements[match.group(0)], template_path.read_text())

    def write_task(self, question):
        task_dir = self.output_dir / question["task_id"]
        if task_dir.exists():
            if not self.overwrite:
                logger.info("Skipping existing task %s", question["task_id"])
                return False
            shutil.rmtree(task_dir)

        replacements = {
            "__TASK_NAME__": self.task_name_for(question),
            "__CATEGORY__": question["category"],
            "__PROMPT__": question["prompt"].rstrip("\n"),
            "__ORACLE_RESPONSE__": question["oracle_response"],
        }
        if "ORACLE_RESPONSE_EOF" in question["oracle_response"]:
            raise ValueError(f"{question['task_id']}: oracle response contains the heredoc delimiter")

        (task_dir / "environment").mkdir(parents=True)
        (task_dir / "solution").mkdir()
        (task_dir / "tests").mkdir()

        for name in ("task.toml", "instruction.md"):
            (task_dir / name).write_text(self._render(self.template_dir / name, replacements))
        shutil.copy2(self.template_dir / "environment" / "Dockerfile", task_dir / "environment" / "Dockerfile")

        solve_path = task_dir / "solution" / "solve.sh"
        solve_path.write_text(self._render(self.template_dir / "solution" / "solve.sh", replacements))
        solve_path.chmod(0o755)

        # The gold answer lives only here, under the harness-mounted tests directory.
        tests_dir = task_dir / "tests"
        task_record = {key: question[key] for key in ("category", "idx", "rule_id", "answer")}
        (tests_dir / "task.json").write_text(json.dumps(task_record, ensure_ascii=False, indent=2) + "\n")
        for name in ("grade.py", "eval_utils.py", "LICENSE-KOR-Bench"):
            shutil.copy2(self.template_dir / "tests" / name, tests_dir / name)
        test_path = tests_dir / "test.sh"
        shutil.copy2(self.template_dir / "tests" / "test.sh", test_path)
        test_path.chmod(0o755)
        return True

    def run(self):
        selected = self.select(self.load_questions())
        self.output_dir.mkdir(parents=True, exist_ok=True)
        written = sum(1 for question in selected if self.write_task(question))
        logger.info("Wrote %d task(s) to %s", written, self.output_dir)
        return written
