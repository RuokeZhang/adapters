#!/bin/bash
# Removes any reward file or report left behind (Harbor reads reward.json before reward.txt).
# No reward is written here, so if grade.py fails Harbor reports a missing reward file instead of
# recording 0. -I keeps files the agent may have left in /tests or /workspace off the import path.
set -eu

mkdir -p /logs/verifier
rm -rf /logs/verifier/reward.json /logs/verifier/reward.txt /logs/verifier/grading_report.json

exec /usr/local/bin/python3 -I /tests/grade.py
