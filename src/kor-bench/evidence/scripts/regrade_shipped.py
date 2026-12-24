"""Regrade upstream's shipped zero-shot replies with upstream's own evaluate_responses and compare with results_0923_main.csv.

Usage: python3 regrade_shipped.py <upstream-checkout> <grade.py>
grade.py is used only for load_eval_utils(), which loads upstream's eval_utils.py unmodified.
"""
import csv
import importlib.metadata
import importlib.util
import json
import sys
from pathlib import Path

CATEGORIES = ["cipher", "counterfactual", "logic", "operation", "puzzle"]
EXPECTED_MODELS = 37

upstream_dir, grade_path = Path(sys.argv[1]), Path(sys.argv[2])
spec = importlib.util.spec_from_file_location("adapter_grade", grade_path)
adapter_grade = importlib.util.module_from_spec(spec)
spec.loader.exec_module(adapter_grade)
eval_utils = adapter_grade.load_eval_utils()
antlr4_installed = importlib.util.find_spec("antlr4") is not None
antlr4_version = importlib.metadata.version("antlr4-python3-runtime") if antlr4_installed else None
latex_parser_working = bool(eval_utils.compare_math_expressions("[[5 + 5i]]", "[[5+5i]]"))
print("antlr4_installed", antlr4_installed, "antlr4_version", antlr4_version)
print("latex_parser_working", latex_parser_working)

published = {}
with open(upstream_dir / "eval/results_0923_main.csv") as csv_file:
    for row in csv.DictReader(csv_file):
        if row["mode"] == "zero-shot":
            published[row["model_name"]] = row

results_dir = upstream_dir / "results/0923_main"
models = sorted({path.name.split("_")[0] for path in results_dir.glob("*_zero-shot.jsonl")})
assert len(models) == EXPECTED_MODELS, len(models)
assert set(models) == set(published), sorted(set(models) ^ set(published))

cells_equal = cells_total = 0
regraded = {}
for model in models:
    regraded[model] = {}
    for category in CATEGORIES:
        path = results_dir / f"{model}_{category}_zero-shot.jsonl"
        records = [json.loads(line) for line in path.read_text().split("\n") if line.strip()]
        assert len(records) == 250, (path, len(records))
        results = eval_utils.evaluate_responses(records, category, "zero-shot")
        correct = sum(bool(result["is_correct"]) for result in results)
        regraded[model][category] = correct
        cells_total += 1
        cells_equal += correct == int(published[model][f"{category}_correct"])
print("model_category_cells", cells_total, "equal_to_published_csv", cells_equal)

for model in models:
    total = sum(regraded[model].values())
    print(f"{model} operation {regraded[model]['operation']}/250 published {published[model]['operation_correct']}/250 "
          f"overall {total}/1250 = {100 * total / 1250:.2f}% published {published[model]['total_correct']}/1250")
