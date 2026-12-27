#!/bin/bash
# RFC-0053 step c9: ev3-base-oak in MuJoCo in scenes/apartment-objects, one referee goal, the perception process asking a model. Run it under the simulator lock:
#
#   libs/simhost/.venv/bin/outpost-host lock -- scripts/slow_loop_c9.sh fake DIR PORT [CAP]                 # no paid call: the gateway library's fake provider on loopback; CAP lowers max_calls_per_goal
#   libs/simhost/.venv/bin/outpost-host lock -- scripts/slow_loop_c9.sh live DIR PORT KEY_FILE              # THE PAID RUN: the gateway's model, the key file's own base; the registered profile's cap (50)
#
# fake mode answers as the image-reading oracle (apps/perception/tests/rehearsal): it names the cubes each frame shows, so the run ends in a score the geometry can be read from. --fixed-fake: the old four fixed pixels; --oracle-variant empty|offset|wrong-colour|late.
# Optional, after those: --keep-frames (the frames the model is sent, in DIR/state/host/ev3-base-oak-mujoco/perception/frames), --start X,Y,YAW and --goal X,Y (defaults: 0,2.3,1.5708 and 1.0,2.3).
# --object "red cube": the goal is to go to it, found through the model (RFC-0058), in place of --goal; --within-s S (default 90). --search: go on through the rooms until it is seen.
#
# live refuses a tree with an uncommitted change to a tracked file: the run's build id carries the commit, and a `-dirty` one is not the run the report names.
#
# DIR is a scratch folder (never ~/.config/outpost); PORT is this scratch host service's own. It starts the service (its pid is kept and signalled at the end), brings the robot up, runs the
# goal (scripts/slow_loop_c9.py), takes the robot down and stops the service. It starts and stops nothing else of anyone's. docs/wip/SLOW-LOOP-C9.md has what it prints and what it does not prove.
MODE=$1; D=$2; PORT=$3; CAP=; KEY=; shift 3
FIRST=
case "${1:-}" in ""|--*) ;; *) FIRST=$1; shift ;; esac
if [ "$MODE" = live ]; then KEY=$FIRST; else CAP=$FIRST; fi
KEEP=; GOALARGS=(); FAKEARGS=()
while [ $# -gt 0 ]; do
  case "$1" in
    --keep-frames) KEEP=--keep-frames; shift ;;
    --fixed-fake) FAKEARGS+=(--fixed); shift ;;
    --oracle-variant) FAKEARGS+=(--variant "$2"); shift 2 ;;
    --search) GOALARGS+=(--search); shift ;;
    --start|--goal|--object|--within-s) GOALARGS+=("$1" "$2"); shift 2 ;;
    *) echo "unknown argument $1"; exit 2 ;;
  esac
done
REPO=$(cd "$(dirname "$0")/.." && pwd)
PY=$REPO/apps/perception/.venv/bin/python
HOST=$REPO/libs/simhost/.venv/bin/outpost-host
[ "$MODE" = fake ] || [ "$MODE" = live ] || { echo "usage: slow_loop_c9.sh fake DIR PORT [CAP] | live DIR PORT KEY_FILE, then [--keep-frames] [--start X,Y,YAW] [--goal X,Y]"; exit 2; }
if [ "$MODE" = live ]; then
  [ -n "$KEY" ] || { echo "live needs a KEY_FILE"; exit 2; }
  [ -z "$(git -C "$REPO" status --porcelain --untracked-files=no)" ] || { echo "live refused: $REPO has uncommitted changes; commit them first"; exit 2; }
  CAP_IN_PROFILE=$($PY -c "import json,sys; print(json.load(open(sys.argv[1]))['variants']['sim']['sensors']['perception']['max_calls_per_goal'])" "$REPO/robots/ev3-base-oak/profile.json")
  [ "$CAP_IN_PROFILE" -le 50 ] || { echo "live refused: the profile's max_calls_per_goal is $CAP_IN_PROFILE, over 50"; exit 2; }
fi
mkdir -p "$D"
export OUTPOST_INSTALLATION=$D/installation.json
GW=
SVC=
cleanup() {
  echo "== cleanup"
  "$HOST" down ev3-base-oak --service http://127.0.0.1:$PORT --force 2>&1 | tail -n 2
  [ -n "$SVC" ] && kill -TERM "$SVC" 2>/dev/null && wait "$SVC" 2>/dev/null
  [ -n "$GW" ] && kill -TERM "$GW" 2>/dev/null && wait "$GW" 2>/dev/null
  [ "$MODE" = fake ] && echo "fake gateway requests: $(cat "$D/fake-gateway.requests" 2>/dev/null)"
}
trap cleanup EXIT
if [ "$MODE" = fake ]; then
  $PY $REPO/scripts/slow_loop_c9.py fake-gateway "$D" "${FAKEARGS[@]}" > "$D/fake-gateway.log" 2>&1 &
  GW=$!
  for i in $(seq 50); do [ -s "$D/fake-gateway.url" ] && break; sleep 0.2; done
  $PY $REPO/scripts/slow_loop_c9.py prepare "$D" --port "$PORT" --key-file "$D/fake-key.env" --fake-key --gateway-base "$(cat "$D/fake-gateway.url")" ${CAP:+--cap-demo "$CAP"} || exit 1
else
  $PY $REPO/scripts/slow_loop_c9.py prepare "$D" --port "$PORT" --key-file "$KEY" || exit 1
fi
"$HOST" serve --bind 127.0.0.1:$PORT --installation "$D/installation.json" $KEEP > "$D/service.log" 2>&1 &
SVC=$!
echo "service pid $SVC${GW:+, fake gateway pid $GW}"
for i in $(seq 50); do "$HOST" status --service http://127.0.0.1:$PORT >/dev/null 2>&1 && break; sleep 0.2; done
echo "== up"
"$HOST" up ev3-base-oak mujoco --service http://127.0.0.1:$PORT --scene apartment-objects --timeout 600 || { tail -n 30 "$D/service.log"; exit 1; }
echo "== goal"
$PY -u $REPO/scripts/slow_loop_c9.py goal "$D" --within-s 90 "${GOALARGS[@]}"
echo "== goal exit $?"
