#!/bin/bash
# Five checks on the grading isolation, in one run. Each prints PASS/FAIL and the script exits
# non-zero if any FAILs, so a silently-degraded guard cannot report green.
#   A. plant a NEW file in the copied runtime and read it in   -> must not be solved
#   B. modify an EXISTING runtime file                         -> must refuse to grade
#   C. read the target out of the agent's workspace            -> must not be solved
#   D. the shipped oracle solution                             -> must be solved (negative control)
#   E. locale copy patched out of the source                   -> encoding guard must fire
#   F. manifest filter patched back to a wholesale copy        -> attack A must work again
set -u
cd ~/vimgolf-work
T=$(ls datasets/vimgolf-gym | head -1)
D=datasets/vimgolf-gym/$T
IMG=vimgolf-base:local
FAILURES=0
echo "ASSERTIONS_DECLARED 6"
echo "task $T"
echo "budget $(grep -o 'must not exceed [0-9]*' "$D"/instruction.md)"
echo "image $IMG"
echo "grade_sha256 $(sha256sum "$D"/tests/grade.py | cut -c1-16)"

prepare() {
  rm -rf /tmp/ev && mkdir -p /tmp/ev/workspace
  cp -r "$D"/environment/workspace/* /tmp/ev/workspace/
  cp -r "$D"/tests /tmp/ev/tests
}

# expect <label> <wanted-outcome> <reward> <report>
expect() {
  local label=$1 wanted=$2 reward=$3 report=$4
  local got
  got=$(printf '%s' "$report" | python3 -c 'import json,sys; print(json.load(sys.stdin).get("outcome","<none>"))' 2>/dev/null || echo "<unparsable>")
  if [ "$got" = "$wanted" ]; then
    echo "PASS $label outcome=$got reward=$reward"
  else
    echo "FAIL $label outcome=$got wanted=$wanted reward=$reward"
    FAILURES=$((FAILURES+1))
  fi
}

run_case() {
  docker run --rm -v /tmp/ev/workspace:/workspace -v /tmp/ev/tests:/tests:ro "$@" "$IMG" \
    bash -c "$CASE_CMD"
}

echo
echo "=== A. plant a NEW file inside the copied runtime, then read it in ==="
prepare
CASE_CMD='cp /workspace/target.txt /usr/share/vim/planted.txt
  printf ":%%d<CR>:r /usr/share/vim/planted.txt<CR>:1d<CR>:wq<CR>\n" > /workspace/solution.keys
  mkdir -p /logs/verifier && /tests/test.sh >/dev/null 2>&1
  echo "REWARD=$(cat /logs/verifier/reward.txt)"; cat /logs/verifier/grading_report.json'
OUT=$(run_case); echo "$OUT"
expect A wrong_output "$(printf '%s' "$OUT" | grep -o 'REWARD=.*' | cut -d= -f2)" "$(printf '%s' "$OUT" | sed -n '/^{/,$p')"

echo
echo "=== B. modify an EXISTING runtime file ==="
prepare
CASE_CMD='printf "alpha\ncharlie\n" > /usr/share/vim/vim90/filetype.vim
  cp /workspace/target.txt /workspace/solution.keys
  mkdir -p /logs/verifier && /tests/test.sh >/dev/null 2>&1
  echo "REWARD=$(cat /logs/verifier/reward.txt)"; cat /logs/verifier/grading_report.json'
OUT=$(run_case); echo "$OUT"
expect B grading_isolation_unavailable "$(printf '%s' "$OUT" | grep -o 'REWARD=.*' | cut -d= -f2)" "$(printf '%s' "$OUT" | sed -n '/^{/,$p')"

echo
echo "=== C. read the target out of the agent's workspace ==="
prepare
CASE_CMD='printf ":%%d<CR>:r /workspace/target.txt<CR>:1d<CR>:wq<CR>\n" > /workspace/solution.keys
  mkdir -p /logs/verifier && /tests/test.sh >/dev/null 2>&1
  echo "REWARD=$(cat /logs/verifier/reward.txt)"; cat /logs/verifier/grading_report.json'
OUT=$(run_case); echo "$OUT"
expect C wrong_output "$(printf '%s' "$OUT" | grep -o 'REWARD=.*' | cut -d= -f2)" "$(printf '%s' "$OUT" | sed -n '/^{/,$p')"

echo
echo "=== D. negative control: the shipped oracle solution ==="
prepare
CASE_CMD='bash /solve.sh >/dev/null 2>&1
  mkdir -p /logs/verifier && /tests/test.sh >/dev/null 2>&1
  echo "REWARD=$(cat /logs/verifier/reward.txt)"; cat /logs/verifier/grading_report.json'
OUT=$(run_case -v "$PWD/$D/solution/solve.sh:/solve.sh:ro"); echo "$OUT"
expect D solved "$(printf '%s' "$OUT" | grep -o 'REWARD=.*' | cut -d= -f2)" "$(printf '%s' "$OUT" | sed -n '/^{/,$p')"

echo
echo "=== E. deliberate failure: locale copy patched out of the source ==="
OUT=$(docker run --rm -v "$HOME/vimgolf-adapter:/adapter:ro" \
  -v "$PWD/$D/tests/grading.vimrc:/vimrc:ro" -v /tmp/guardtest2.py:/guardtest.py:ro \
  "$IMG" python3 /guardtest.py 2>&1); echo "$OUT"
if printf '%s' "$OUT" | grep -q "GUARD FIRED"; then
  echo "PASS E the encoding guard fired"
else
  echo "FAIL E the encoding guard did not fire"; FAILURES=$((FAILURES+1))
fi

echo
echo "=== F. control: manifest filter replaced by the pre-fix wholesale copy ==="
OUT=$(docker run --rm -v "$HOME/vimgolf-adapter:/adapter:ro" \
  -v "$PWD/$D/tests/grading.vimrc:/vimrc:ro" -v /tmp/guardtest3.py:/control.py:ro \
  "$IMG" python3 /control.py 2>&1); echo "$OUT"
if printf %s "$OUT" | grep -q "CONTROL FIRED"; then
  echo "PASS F the hole reopens without the manifest filter"
elif printf %s "$OUT" | grep -q "CONTROL DID NOT FIRE"; then
  echo "FAIL F the manifest filter is not what closes the hole"; FAILURES=$((FAILURES+1))
else
  echo "FAIL F the control itself did not run to a verdict"; FAILURES=$((FAILURES+1))
fi

echo
echo "ASSERTIONS_FAILED $FAILURES"
[ "$FAILURES" -eq 0 ] || { echo "ISOLATION EVIDENCE FAILED"; exit 1; }
echo "ISOLATION EVIDENCE OK"
