#!/usr/bin/env bash
# The duck's simulator target, nightly, on this machine (OPEN-ITEMS W7): `make test-core-path ROBOT=duck ENV=pollen`, the core path and then the duck's scenarios.
# GitHub's runners cannot run Pollen's simulator, so these are the targets CI does not carry (the LEGO ones are in ci.yml, job sim-lego).
#
# Its own everything: each target builds its own installation, state folder and ports in a scratch folder under $NIGHTLY_DIR (the tests'
# corepath.Stack: a temporary installation, free ports), never ~/.config/outpost or ~/.local/state/outpost, so the operator's simulator and
# stack are untouched. Each target runs under the simulator lock (outpost-host lock, which the make targets take themselves).
#
# The load guard: the duck's checks are timing-bound (the hardening pass's limit is a 1-minute load under $LOAD_MAX, default 8). The run
# waits for the load to fall below it for up to $LOAD_WAIT_S (default 1800), and when it does not, ends 75 (EX_TEMPFAIL) without running
# anything: a night skipped for load is a failed unit in systemd, never a green night.
#
#   scripts/nightly/nightly-sim.sh [--dry-run]     # --dry-run: the plan and the guard's reading, nothing started
set -u

REPO=$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)
NIGHTLY_DIR=${NIGHTLY_DIR:-/work/robotics-lab/nightly}
LOAD_MAX=${LOAD_MAX:-8}
LOAD_WAIT_S=${LOAD_WAIT_S:-1800}
LOADAVG=${LOADAVG_FILE:-/proc/loadavg}
DAY=$(date +%F)
OUT=$NIGHTLY_DIR/$DAY
DRY=0
[ "${1:-}" = "--dry-run" ] && DRY=1

load() { cut -d' ' -f1 "$LOADAVG"; }
below() { awk -v l="$1" -v m="$LOAD_MAX" 'BEGIN { exit !(l < m) }'; }

TARGETS=("test-core-path ROBOT=duck ENV=pollen")

if [ "$DRY" = 1 ]; then
  echo "nightly duck run: repo $REPO, output $OUT, scratch $NIGHTLY_DIR/tmp, load $(load) (limit $LOAD_MAX, wait up to ${LOAD_WAIT_S}s)"
  for t in "${TARGETS[@]}"; do echo "would run: make $t"; done
  if below "$(load)"; then echo "load guard: would start now"; else echo "load guard: would wait"; fi
  exit 0
fi

mkdir -p "$OUT" "$NIGHTLY_DIR/tmp"
exec > >(tee -a "$OUT/nightly.log") 2>&1
echo "nightly duck run $(date -Is): repo $REPO, load $(load)"

waited=0
until below "$(load)"; do
  if [ "$waited" -ge "$LOAD_WAIT_S" ]; then
    echo "NIGHTLY SKIPPED: load $(load) did not fall below $LOAD_MAX in ${LOAD_WAIT_S}s; nothing ran"
    exit 75
  fi
  sleep 30
  waited=$((waited + 30))
done
echo "load guard: $(load) below $LOAD_MAX after ${waited}s"

# the scratch folder is the tests' temporary directory: their installation, state and sockets are in it, and it is removed with them
export TMPDIR=$NIGHTLY_DIR/tmp
unset OUTPOST_INSTALLATION OUTPOST_SIM_LOCK_HELD
cd "$REPO" || exit 1
rc=0
for t in "${TARGETS[@]}"; do
  name=${t%% *}
  echo "=== make $t $(date -Is) load $(load)"
  # no pipe: the exit status of make is the target's
  make $t >"$OUT/$name.log" 2>&1
  code=$?
  echo "=== make $t EXIT=$code ($(grep -c '^PASS' "$OUT/$name.log") PASS lines, $(grep -c '^FAIL' "$OUT/$name.log") FAIL lines); log $OUT/$name.log"
  [ "$code" -eq 0 ] || rc=1
done
echo "NIGHTLY DUCK $([ $rc -eq 0 ] && echo PASS || echo FAIL)"
exit $rc
