#!/usr/bin/env bash
# Every simulated robot's core path, nightly, on this machine: `make test-core-path ROBOT= ENV= VERIFY=1` for the NXT and the EV3 on MuJoCo and the duck on Pollen's
# simulator (OPEN-ITEMS W7 for the duck's; RFC-0046 CAT-5 for VERIFY=1), the core path and then the robot's scenarios. GitHub's runners cannot run Pollen's simulator;
# CI runs the LEGO targets without VERIFY (ci.yml, job sim-lego). Never `real`: the operator verifies that after a goal driven on the real robot.
#
# VERIFY=1 VERIFY_OUT=$OUT/verified: each passing robot's summary and a copy of its registration with the `verified` block go to $NIGHTLY_DIR/<date>/verified/<robot>/, never into
# this checkout (a dirty tree in the operator's main blocks pulls). The night never commits, adds, stashes or resets: it reports `NIGHTLY CHANGED` for each record it left there
# (to adopt one, copy it over robots/<robot>/ and commit it), and `NIGHTLY STATE <robot> <env> <draft|verified|stale>` for every environment as the
# registry reads it afterwards, `NIGHTLY STALE` for each stale one (a simulator that failed tonight stays as it was and is read against today's profile; `real` is the operator's).
# The result reaches the operator as this log, the unit's journal and a failed unit (exit 1 when a target failed or a registration was refused; a stale reading alone does not
# fail the unit, it is named in the final line).
#
# Its own everything: each target builds its own installation, state folder and ports in a scratch folder under $NIGHTLY_TMP (the tests'
# corepath.Stack: a temporary installation, free ports), never ~/.config/outpost or ~/.local/state/outpost, so the operator's simulator and
# stack are untouched. Each target runs under the simulator lock (outpost-host lock, which the make targets take themselves).
#
# The payload check (RFC-0039 R7): after the core paths, `make test-core-path ROBOT=ev3-base-oak ENV=mujoco ARGS="--only payload --payload-out $OUT/payload"` runs the opt-in payload scenario of
# the EV3 suite (its core path's five stages first): the kit variant against its vanilla body in the same scenario, the record at $OUT/payload/ev3-base-oak/payload-check.json and never
# in the checkout, reported as `NIGHTLY CHANGED` like the verified records (to adopt it, copy it over robots/ev3-base-oak/ and commit it). A FAIL, MARGINAL or inconclusive verdict is
# a record, not a failed night; a target that fails (the data did not come in, the simulator did not start) is. The oak's own core path (VERIFY=1) is not in the night: like the Track3r's, its
# environment is `draft` and the operator verifies it by hand, and the payload target runs its five stages anyway.
#
# The load guard: the duck's checks are timing-bound (the hardening pass's limit is a 1-minute load under $LOAD_MAX, default 8). The run
# waits for the load to fall below it for up to $LOAD_WAIT_S (default 1800), and when it does not, ends 75 (EX_TEMPFAIL) without running
# anything: a night skipped for load is a failed unit in systemd, never a green night.
#
#   scripts/nightly/nightly-sim.sh [--dry-run]     # --dry-run: the plan and the guard's reading, nothing started
set -u
# a systemd user unit's PATH has neither ~/.local/bin (uv) nor ~/.cargo/bin on a stock Ubuntu (svc-1, 2026-12-23); the X3's had them by its desktop session
PATH=$HOME/.local/bin:$HOME/.cargo/bin:$PATH

REPO=$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)
# the output folder: NIGHTLY_DIR, else the installation's layout (<data>/nightly, scripts/folders.py, ADR-0043). The scratch folder (the tests' TMPDIR) is
# $NIGHTLY_TMP; else $NIGHTLY_DIR/tmp when NIGHTLY_DIR was given; else under ~/.cache: never under `data`, where a nightly's scratch would fill the records' disk and its inodes.
if [ -n "${NIGHTLY_DIR:-}" ]; then
  NIGHTLY_TMP=${NIGHTLY_TMP:-$NIGHTLY_DIR/tmp}
else
  NIGHTLY_DIR=$(python3 "$REPO/scripts/folders.py" NIGHTLY_DIR) || { echo "nightly: no output folder: set NIGHTLY_DIR, or name \`data\` in the installation file" >&2; exit 2; }
  NIGHTLY_TMP=${NIGHTLY_TMP:-$HOME/.cache/robotics-lab-nightly}
fi
LOAD_MAX=${LOAD_MAX:-8}
LOAD_WAIT_S=${LOAD_WAIT_S:-1800}
LOADAVG=${LOADAVG_FILE:-/proc/loadavg}
DAY=$(date +%F)
OUT=$NIGHTLY_DIR/$DAY
DRY=0
[ "${1:-}" = "--dry-run" ] && DRY=1

load() { cut -d' ' -f1 "$LOADAVG"; }
below() { awk -v l="$1" -v m="$LOAD_MAX" 'BEGIN { exit !(l < m) }'; }

RECORDS=$OUT/verified
TARGETS=("test-core-path ROBOT=nxt-shooterbot ENV=mujoco VERIFY=1 VERIFY_OUT=$RECORDS" "test-core-path ROBOT=ev3-base ENV=mujoco VERIFY=1 VERIFY_OUT=$RECORDS" "test-core-path ROBOT=duck ENV=pollen VERIFY=1 VERIFY_OUT=$RECORDS")

PAYLOAD=$OUT/payload
PAYLOAD_ROBOT=ev3-base-oak
PAYLOAD_TARGET="test-core-path ROBOT=$PAYLOAD_ROBOT ENV=mujoco ARGS=\"--only payload --payload-out $PAYLOAD\""

# the registry's reading of each robot: tonight's record where there is one, else the checkout's registration
states() {
  if [ -n "${STATES_COMMAND:-}" ]; then "$STATES_COMMAND"; return; fi
  files=()
  for f in "$REPO"/robots/*/registration.json; do
    r=$(basename "$(dirname "$f")")
    if [ -f "$RECORDS/$r/registration.json" ]; then files+=("$RECORDS/$r/registration.json"); else files+=("$f"); fi
  done
  "$REPO/libs/runfile/.venv/bin/python" -m runfile.registry states "${files[@]}"
}

if [ "$DRY" = 1 ]; then
  echo "nightly simulator run: repo $REPO, output $OUT, scratch $NIGHTLY_TMP, load $(load) (limit $LOAD_MAX, wait up to ${LOAD_WAIT_S}s)"
  for t in "${TARGETS[@]}"; do echo "would run: make $t"; done
  echo "would run: make $PAYLOAD_TARGET"
  if below "$(load)"; then echo "load guard: would start now"; else echo "load guard: would wait"; fi
  exit 0
fi

mkdir -p "$OUT" "$NIGHTLY_TMP"
exec > >(tee -a "$OUT/nightly.log") 2>&1
echo "nightly simulator run $(date -Is): repo $REPO, load $(load)"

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
export TMPDIR=$NIGHTLY_TMP
unset OUTPOST_INSTALLATION OUTPOST_SIM_LOCK_HELD
cd "$REPO" || exit 1
# what the machine did in each second, and a failed target's recordings: a moment when the control loop ran slow cannot be explained from a log (busy.py). Neither decides anything.
BUSY=$OUT/busy.jsonl
python3 "$REPO/scripts/nightly/busy.py" record "$BUSY" &
busy=$!
export CORE_PATH_KEPT=$OUT/kept
rc=0
for t in "${TARGETS[@]}"; do
  robot=${t#*ROBOT=}; robot=${robot%% *}
  name=${t%% *}-$robot
  echo "=== make $t $(date -Is) load $(load)"
  # no pipe: the exit status of make is the target's
  make $t >"$OUT/$name.log" 2>&1
  code=$?
  echo "=== make $t EXIT=$code ($(grep -c '^PASS' "$OUT/$name.log") PASS lines, $(grep -c '^FAIL' "$OUT/$name.log") FAIL lines); log $OUT/$name.log"
  [ "$code" -eq 0 ] || rc=1
done
name=payload-check-$PAYLOAD_ROBOT
echo "=== make $PAYLOAD_TARGET $(date -Is) load $(load)"
make test-core-path ROBOT=$PAYLOAD_ROBOT ENV=mujoco "ARGS=--only payload --payload-out $PAYLOAD" >"$OUT/$name.log" 2>&1
code=$?
echo "=== make $PAYLOAD_TARGET EXIT=$code ($(grep -c '^PASS' "$OUT/$name.log") PASS lines, $(grep -c '^FAIL' "$OUT/$name.log") FAIL lines); log $OUT/$name.log"
[ "$code" -eq 0 ] || rc=1
kill "$busy" 2>/dev/null
python3 "$REPO/scripts/nightly/busy.py" read "$BUSY" 5 | sed 's/^/NIGHTLY BUSY /'
[ ! -d "$CORE_PATH_KEPT" ] || echo "NIGHTLY KEPT the recordings of the targets that failed: $CORE_PATH_KEPT"
stale=0
while read -r line; do
  [ -n "$line" ] || continue
  echo "NIGHTLY STATE $line"
  case $line in
    *" stale") echo "NIGHTLY STALE ${line% *}"; stale=$((stale + 1)) ;;
    *" refused "*) echo "NIGHTLY REFUSED $line"; rc=1 ;;
  esac
done < <(states 2>&1)
changed=$(cd "$OUT" 2>/dev/null && find verified payload -type f 2>/dev/null | sort)
[ -z "$changed" ] || echo "$changed" | sed "s|^|NIGHTLY CHANGED (not committed; in $OUT) |"
echo "NIGHTLY SIM $([ $rc -eq 0 ] && echo PASS || echo FAIL)$([ "$stale" -eq 0 ] || echo " ($stale stale)")"
exit $rc
