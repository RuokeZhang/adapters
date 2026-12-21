#!/bin/bash
# Removes any reward file the agent left behind (Harbor reads reward.json before reward.txt),
# then always writes reward.txt. -I keeps files the agent may have left in /tests or /workspace
# off the import path.
set -eu

mkdir -p /logs/verifier
rm -rf /logs/verifier/reward.json /logs/verifier/reward.txt
echo 0 > /logs/verifier/reward.txt

exec /usr/local/bin/python3 -I /tests/grade.py
