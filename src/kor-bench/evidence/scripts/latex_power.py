import importlib.util
from pathlib import Path
spec = importlib.util.spec_from_file_location("g", Path("src/kor_bench/task-template/tests/grade.py"))
g = importlib.util.module_from_spec(spec); spec.loader.exec_module(g)
task = {"category": "operation", "idx": "121", "rule_id": "13", "answer": "[[5+5i]]"}
print("result", g.grade("[[9^{9^{9^9}}]]", task, g.load_eval_utils()))
