#!/usr/bin/env bash
# One exploration batch (docs/wip/EXPLORE-PROGRESS.md): K runs from the dock, each after a simulator reset (fresh mapd),
# each an Observatory run. Usage: sim/explore_batch.sh BATCH K [MINUTES]   e.g. sim/explore_batch.sh b1 2 20
# FIRST=n numbers the runs from n (a batch that already has runs); PREFIX=p names them p-BATCH-rN (default explore). ARGS="..." passes options to duck-explore (e.g.
# ARGS=--object-costs). Prints one "RUN <name> EXIT=<code>" line per run, then "BATCH <name> DONE".
set -u
batch=$1 k=$2 minutes=${3:-20}
cd "$(dirname "$0")/.."
# the navigator never reads the installation, so the data folder is handed to it: OBSERVATORY_DATA, else the installation's `data` (scripts/folders.py, ADR-0043)
data=${OBSERVATORY_DATA:-$(python3 ../../scripts/folders.py OBSERVATORY_DATA)} || exit 1
for i in $(seq 1 "$k"); do
  name="${PREFIX:-explore}-$batch-r$((i + ${FIRST:-1} - 1))"
  .venv/bin/python sim/reset_sim.py || { echo "RUN $name RESET FAILED"; exit 1; }
  # shellcheck disable=SC2086 # ARGS is a list of options, split on purpose
  .venv/bin/duck-explore --minutes "$minutes" --out "runs/$name" --data "$data" ${ARGS:-}
  echo "RUN $name EXIT=$?"
done
echo "BATCH $batch DONE"
