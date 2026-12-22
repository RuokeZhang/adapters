#!/bin/bash
# One run of the oracle evidence from one source tree: generation, self-tests, probes, the full
# oracle job, its per-task check and a negative control. Run on the server. The shipped-response
# comparison (shipped_vs_grader.py) and the adapter validator run separately.
set -u -o pipefail
export PATH="$HOME/.local/bin:$PATH"
ADAPTER=$HOME/korbench-adapter
HARBOR_PYTHON=$HOME/.local/share/uv/tools/harbor/bin/python
abort() { echo "ABORT: $*"; exit 1; }
cd ~/korbench-work || abort "no ~/korbench-work"
exec 9> chain.lock
flock -n 9 || abort "another chain is running"
STAMP=$(date +%Y%m%d-%H%M%S)

echo "PREREGISTERED tasks=1250 parity_tasks=125 oracle_reward_1=1250 job_checks=17_failed_0 probe_assertions=66_failed_0 selftests=22_run_0_failed negative_control=verify_job_fails_exactly_6_named_checks_on_parity_dataset"
GRADE_SHA=$(sha256sum $ADAPTER/src/kor_bench/task-template/tests/grade.py | cut -c1-64) || abort "hashing grade.py failed"
echo "source_grade_sha256 $GRADE_SHA"
echo "source_test_sh_sha256 $(sha256sum $ADAPTER/src/kor_bench/task-template/tests/test.sh | cut -c1-64)"
echo "source_eval_utils_sha256 $(sha256sum $ADAPTER/src/kor_bench/task-template/tests/eval_utils.py | cut -c1-64)"
echo "source_test_grading_sha256 $(sha256sum $ADAPTER/test_grading.py | cut -c1-64)"

echo "=== 1/6 generate tasks from the pinned upstream download ==="
rm -rf datasets/kor-bench datasets/kor-bench-parity || abort "could not clear old datasets"
[ ! -e datasets/kor-bench ] && [ ! -e datasets/kor-bench-parity ] || abort "old datasets still present"
PYTHONPATH=$ADAPTER/src python3 -m kor_bench.main --output-dir datasets/kor-bench 2>&1 | tail -1
[ "${PIPESTATUS[0]}" -eq 0 ] || abort "full generation failed"
PYTHONPATH=$ADAPTER/src python3 -m kor_bench.main --output-dir datasets/kor-bench-parity --split parity 2>&1 | tail -1
[ "${PIPESTATUS[0]}" -eq 0 ] || abort "parity generation failed"
FULL=$(find datasets/kor-bench -mindepth 1 -maxdepth 1 -type d | wc -l)
PARITY=$(find datasets/kor-bench-parity -mindepth 1 -maxdepth 1 -type d | wc -l)
echo "task_dirs=$FULL parity_task_dirs=$PARITY"
[ "$FULL" -eq 1250 ] && [ "$PARITY" -eq 125 ] || abort "unexpected task counts"
tree_hash() { (cd "$1" && find . -type f | LC_ALL=C sort | xargs sha256sum | sha256sum | cut -c1-64); }
TREE_BEFORE=$(tree_hash datasets/kor-bench) || abort "tree hash failed"
echo "dataset_tree $TREE_BEFORE"
for file in grade.py test.sh eval_utils.py; do
    HASHED=$(sha256sum datasets/kor-bench/*/tests/$file datasets/kor-bench-parity/*/tests/$file | wc -l) || abort "hashing $file failed"
    [ "$HASHED" -eq 1375 ] || abort "hashed $HASHED copies of $file, expected 1375"
    HASHES=$(sha256sum datasets/kor-bench/*/tests/$file datasets/kor-bench-parity/*/tests/$file | cut -c1-64 | sort -u) || abort "hashing $file failed"
    SOURCE=$(sha256sum $ADAPTER/src/kor_bench/task-template/tests/$file | cut -c1-64) || abort "hashing source $file failed"
    echo "distinct_${file}_sha256_in_datasets $HASHES"
    [ "$HASHES" = "$SOURCE" ] || abort "dataset $file differs from source"
done

echo "=== 2/6 task image and self-tests in it ==="
docker build -q -t kor-bench-task:local datasets/kor-bench/cipher-001/environment > /dev/null || abort "image build failed"
{ echo "image kor-bench-task:local $(docker image inspect -f '{{.Id}}' kor-bench-task:local)"
  echo "test_grading_sha256 $(sha256sum $ADAPTER/test_grading.py | cut -c1-64)"
  docker run --rm --network none -v "$ADAPTER:/adapter-ro:ro" kor-bench-task:local bash -c \
    "cp -r /adapter-ro /adapter && cd /adapter && python3 -m unittest test_grading -v 2>&1"
  echo "docker_unittest_exit=$?"
} > logs/selftests-$STAMP.log 2>&1
grep -E "^Ran |^OK|^FAILED|docker_unittest_exit" logs/selftests-$STAMP.log
grep -q "^docker_unittest_exit=0$" logs/selftests-$STAMP.log && grep -q "^Ran 22 tests" logs/selftests-$STAMP.log \
    && grep -q "^OK$" logs/selftests-$STAMP.log || abort "self-tests failed or count changed"

echo "=== 3/6 reward-hack probes against the real test.sh ==="
bash $ADAPTER/evidence/scripts/reward-hack-probes.sh datasets/kor-bench kor-bench-task:local > logs/reward-hack-probes-$STAMP.log 2>&1
status=$?; grep -E "^(ASSERTIONS|PASS|FAIL|ABORT|grade_sha256|test_sh_sha256)" logs/reward-hack-probes-$STAMP.log
[ $status -eq 0 ] || abort "probes exit=$status"
grep -q "^ASSERTIONS_CHECKED 66$" logs/reward-hack-probes-$STAMP.log && grep -q "^ASSERTIONS_FAILED 0$" logs/reward-hack-probes-$STAMP.log \
    || abort "probe summary is not 66 checked, 0 failed"

echo "=== 4/6 full oracle run ==="
JOB_NAME=kor-bench-oracle-$STAMP
[ ! -e "jobs/$JOB_NAME" ] || abort "jobs/$JOB_NAME already exists; Harbor would resume it"
harbor run -c $ADAPTER/run_kor-bench.yaml --job-name "$JOB_NAME" > logs/oracle-$STAMP.log 2>&1
status=$?; echo "oracle exit=$status"
[ $status -eq 0 ] || abort "harbor run exit=$status"
JOB=jobs/$JOB_NAME
[ -f "$JOB/result.json" ] || abort "no result.json in $JOB"
echo "job=$JOB"
tr "\r" "\n" < logs/oracle-$STAMP.log | grep -vE "^\s*$" | tail -16
TREE_AFTER=$(tree_hash datasets/kor-bench) || abort "tree hash failed"
echo "dataset_tree_after_run $TREE_AFTER"
[ "$TREE_AFTER" = "$TREE_BEFORE" ] || abort "dataset changed during the run"

echo "=== 5/6 per-task verification, scoped to $JOB ==="
"$HARBOR_PYTHON" $ADAPTER/evidence/scripts/verify-job.py "$JOB" datasets/kor-bench "$GRADE_SHA" 1250 > logs/oracle-per-task-$STAMP.json 2> logs/oracle-verify-$STAMP.log
status=$?; cat logs/oracle-verify-$STAMP.log
[ $status -eq 0 ] || abort "per-task verification exit=$status"
grep -q "^ASSERTIONS_DECLARED 17$" logs/oracle-verify-$STAMP.log && grep -q "^ASSERTIONS_FAILED 0$" logs/oracle-verify-$STAMP.log \
    || abort "per-task verification summary missing or count changed"

echo "=== 6/6 negative control: the verifier must reject this job against the parity dataset ==="
"$HARBOR_PYTHON" $ADAPTER/evidence/scripts/verify-job.py "$JOB" datasets/kor-bench-parity "$GRADE_SHA" 125 > /dev/null 2> logs/oracle-verify-negative-control-$STAMP.log
status=$?; grep -E "^(ASSERTIONS|FAIL)" logs/oracle-verify-negative-control-$STAMP.log
[ $status -eq 1 ] || abort "negative control exit=$status, expected 1"
grep -q "^Traceback" logs/oracle-verify-negative-control-$STAMP.log && abort "negative control crashed instead of rejecting"
EXPECTED_FAILS="FAIL every report's category, idx and rule_id equal its task.json
FAIL every trial's task checksum equals Harbor's checksum of the dataset task
FAIL job finished with every trial completed, none errored, pending, running or cancelled
FAIL job's only eval is the oracle on kor-bench
FAIL the reports name as many distinct questions as there are tasks
FAIL trial task names equal the dataset's, no duplicates"
ACTUAL_FAILS=$(grep "^FAIL " logs/oracle-verify-negative-control-$STAMP.log | cut -d: -f1 | LC_ALL=C sort)
[ "$ACTUAL_FAILS" = "$EXPECTED_FAILS" ] || abort "negative control failed a different set of checks"
grep -q "^ASSERTIONS_DECLARED 17$" logs/oracle-verify-negative-control-$STAMP.log && grep -q "^ASSERTIONS_FAILED 6$" logs/oracle-verify-negative-control-$STAMP.log \
    || abort "negative control summary is not 17 declared, 6 failed"
echo "negative control rejected as expected (exit=$status)"

echo "STAMP=$STAMP"
echo "=== CHAIN DONE ==="
