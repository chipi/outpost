#!/usr/bin/env bash
# The learning arc's night A/B on the duck (docs/wip/HANDOVER-2026-12-07.md, "The night run"; the operator chose to run it, 2026-12-19): no fix (`off`) against
# `--nav-fix detour` (`detour`) on challenges 29 to 31, seeds 301 to 308 with the depth impairment seeded per scene, six repeats repeat-major, the two sides interleaved per
# scene and the side that goes first alternating per repeat: 288 runs. The keep rule, fixed before the data: `detour` has fewer failed runs than `off` with Fisher one-sided
# p under 0.05, no contact, and no more refusals or timeouts (scripts/stabilize/ab_summary.py prints it).
#
# The evaluator's path: every run is `outpost-runner challenge` (the course brings the duck up through a host service with `up {referee: false}`, places it per seed with
# `place`, and takes the navigator's own `--nav-fix` through `Remote` to the payload). The service is a private one on a free port of its own, over a scratch installation
# (libs/runner/src/outpost_runner/privatehost.py is the same arrangement for an evaluation); the operator's service (8050) is read (/status) and, when the duck is up there
# with its referee, the duck is taken down with `outpost-host down duck` first and brought back with `outpost-host up duck pollen` at the end (the one simulator the duck needs
# is then this job's: RFC-0044-PLAN step 5, "the operator's duck was down from 09:05 to 10:19"). Nothing else reaches 8050, 8060 or 8070.
#
# MAXLOAD (default 8): each run waits for the 1-minute load to fall under it; every run's start and end load is in the log and in OUT/loads.tsv.
#
#   outpost-host lock -- scripts/stabilize/night_ab.sh OUT [first-rep] [last-rep]        OUT/rep<k>/{off,detour}/ch<c>-s<s>/run-*/result.json, as ab_summary.py reads
#   SCENES="30:305" ...  limits the scenes (chapter:seed, space separated; default all 24): the smoke is one scene, one repeat, both sides.
#   Resumable: a side's scene that has a result.json already is skipped.
set -u

REPO=$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)
OUT=$(realpath -m "${1:?usage: night_ab.sh OUT [first-rep] [last-rep]}"); K0=${2:-1}; K1=${3:-6}
MAXLOAD=${MAXLOAD:-8}
SCENES=${SCENES:-$(for c in 29 30 31; do for s in 301 302 303 304 305 306 307 308; do printf '%s:%s ' $c $s; done; done)}
HOST=$REPO/libs/simhost/.venv/bin/outpost-host
RUNNER=$REPO/libs/runner/.venv/bin/outpost-runner
POLLEN=${OUTPOST_POLLEN_DIR:-/work/pollen}
OPERATORS=http://127.0.0.1:8050

[ -n "${OUTPOST_SIM_LOCK_HELD:-}" ] || { echo "night_ab: run it under the simulator lock: $HOST lock -- $0 ..." >&2; exit 2; }
for f in "$HOST" "$RUNNER" "$REPO/robots/duck/.venv/bin/python"; do [ -x "$f" ] || { echo "night_ab: $f is missing (make sync-libs sync-robots)" >&2; exit 2; }; done
for d in microduck microduck_rl; do [ -d "$POLLEN/$d" ] || { echo "night_ab: no $POLLEN/$d (OUTPOST_POLLEN_DIR)" >&2; exit 2; }; done

load() { cut -d' ' -f1-3 /proc/loadavg; }
mkdir -p "$OUT"
SCR=$(mktemp -d -p "$([ -w /dev/shm ] && echo /dev/shm || echo "$OUT")" nsab-XXXXXX)      # short: a unix socket path is limited to ~100 bytes
export TMPDIR=$SCR
mkdir -p "$SCR/state" "$SCR/service-data" "$SCR/gate-data" "$OUT/data"
for p in $(seq 18150 18199); do ss -ltn "sport = :$p" 2>/dev/null | grep -q LISTEN || break; done
URL=http://127.0.0.1:$p
cat > "$SCR/installation.json" <<EOF
{"installation": 1, "data": "$OUT/data", "index": "$SCR/state/index.sqlite", "state": "$SCR/state",
 "simulators": {"pollen": {"microduck": "$POLLEN/microduck", "microduck_rl": "$POLLEN/microduck_rl", "cargo_bin": "$HOME/.cargo/bin"}},
 "environments": [{"robot": "duck", "environment": "pollen", "host": "$URL", "spawn": [0.0, 0.0, 0.0]}],
 "robots": {"duck": {"registration": "$REPO/robots/duck/registration.json"}}}
EOF
export OUTPOST_INSTALLATION=$SCR/installation.json

echo "night_ab $(date -Is): commit $(git -C "$REPO" rev-parse HEAD) dirty=$(git -C "$REPO" status --porcelain --untracked-files=no | wc -l) maxload $MAXLOAD reps $K0-$K1 scenes: $SCENES"
echo "night_ab: private host service $URL, scratch $SCR, out $OUT, load $(load)"

# the operator's duck: read its state (a /status read), take it down only when it is up
WAS_UP=${RESTORE_DUCK:-0}      # RESTORE_DUCK=1: bring the duck up at the end although it is down now (a first try took it down and timed out)
if curl -fsS "$OPERATORS/status" | grep -q '"duck": {"state": "up"'; then WAS_UP=1; fi
SVC=
settled() {      # /status reads until the operator's service has no operation running on the duck (a `down` can outlast its 300 s)
  for _ in $(seq 120); do curl -fsS "$OPERATORS/status" | grep -q '"duck": {[^}]*"op"' || return 0; sleep 5; done
}
restore() {
  rc=$?
  if [ -n "$SVC" ]; then
    "$HOST" down duck --service "$URL" --timeout 120 || "$HOST" down duck --service "$URL" --force --timeout 120
    kill -TERM -- "-$SVC" 2>/dev/null; sleep 3; kill -KILL -- "-$SVC" 2>/dev/null
  fi
  if [ "$WAS_UP" = 1 ]; then
    echo "night_ab: the operator's duck was up: bringing it back ($(date +%T))"
    settled
    env -u OUTPOST_INSTALLATION "$HOST" up duck pollen --timeout 900; echo "night_ab: up duck pollen EXIT=$?"
    settled      # an `up` can outlast its 900 s (the smoke's: its restart loop took a second try); the service goes on
    echo "night_ab: the operator's duck: $(curl -fsS "$OPERATORS/status" | grep -o '"duck": {[^}]*}')"
  fi
  [ -n "${KEEP_SCRATCH:-}" ] || rm -rf "$SCR"
  echo "night_ab: ended $(date -Is) exit $rc"
}
trap restore EXIT
if [ "$WAS_UP" = 1 ]; then
  echo "night_ab: the operator's duck is up on pollen: taking it down ($(date +%T))"
  env -u OUTPOST_INSTALLATION "$HOST" down duck --timeout 300 || echo "night_ab: down duck outlasted its timeout; reading /status"
fi
settled
curl -fsS "$OPERATORS/status" | grep -q '"duck": {"state": "down"' || { echo "night_ab: the operator's duck is not down: nothing started" >&2; exit 2; }

(cd "$REPO" && OBSERVATORY_DATA=$SCR/service-data OUTPOST_GATE_DATA=$SCR/gate-data exec setsid "$HOST" serve --bind "${URL#http://}" --installation "$SCR/installation.json") \
  > "$SCR/host.log" 2>&1 &
SVC=$!
for _ in $(seq 60); do curl -fsS "$URL/environments" > /dev/null 2>&1 && break; kill -0 "$SVC" 2>/dev/null || { cat "$SCR/host.log" >&2; exit 2; }; sleep 1; done
curl -fsS "$URL/environments" > /dev/null || { echo "night_ab: the private service did not answer" >&2; exit 2; }

run() {
  local k=$1 c=$2 s=$3 side=$4
  local fix=(); [ "$side" = detour ] && fix=(--nav-fix detour)
  ls "$OUT/rep$k/$side/ch$c-s$s"/run-*/result.json > /dev/null 2>&1 && { echo "=== rep $k $side ch$c-s$s already done"; return; }
  while awk -v m="$MAXLOAD" '{exit !($1 >= m)}' /proc/loadavg; do sleep 30; done
  local l0; l0=$(load)
  echo "=== rep $k $side ch$c-s$s $(date +%T) load $l0"
  "$RUNNER" challenge "$c" --runs 1 --seed "$s" --depth-impairment "$s" "${fix[@]}" --keep-up \
    --robot duck --environment pollen --host-service "$URL" --data "$OUT/data" --out "$OUT/rep$k/$side"
  local rc=$? l1; l1=$(load)
  echo "RUN_EXIT=$rc rep $k $side ch$c-s$s load $l1"
  printf '%s\t%s\t%s\t%s\t%s\t%s\t%s\n' "$k" "$side" "ch$c-s$s" "$(date -Is)" "$l0" "$l1" "$rc" >> "$OUT/loads.tsv"
}
for k in $(seq "$K0" "$K1"); do
  if [ $((k % 2)) = 1 ]; then sides="off detour"; else sides="detour off"; fi
  for cs in $SCENES; do
    for side in $sides; do run "$k" "${cs%%:*}" "${cs##*:}" "$side"; done
  done
done
echo ALLDONE
