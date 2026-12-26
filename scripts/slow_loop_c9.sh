#!/bin/bash
# RFC-0053 step c9: ev3-base-oak in MuJoCo in scenes/apartment-objects, one referee goal, the perception process asking a model. Run it under the simulator lock:
#
#   libs/simhost/.venv/bin/outpost-host lock -- scripts/slow_loop_c9.sh fake DIR PORT CAP                  # no paid call: the gateway library's fake provider on loopback
#   libs/simhost/.venv/bin/outpost-host lock -- scripts/slow_loop_c9.sh live DIR PORT CAP KEY_FILE          # THE PAID RUN: the gateway's model, the key file's own base; CAP <= 50
#
# DIR is a scratch folder (never ~/.config/outpost); PORT is this scratch host service's own. It starts the service (its pid is kept and signalled at the end), brings the robot up, runs the
# goal (scripts/slow_loop_c9.py), takes the robot down and stops the service. It starts and stops nothing else of anyone's. docs/wip/SLOW-LOOP-C9.md has what it prints and what it does not prove.
MODE=$1; D=$2; PORT=$3; CAP=$4; KEY=${5:-}
REPO=$(cd "$(dirname "$0")/.." && pwd)
PY=$REPO/apps/perception/.venv/bin/python
HOST=$REPO/libs/simhost/.venv/bin/outpost-host
[ "$MODE" = fake ] || [ "$MODE" = live ] || { echo "usage: slow_loop_c9.sh fake|live DIR PORT CAP [KEY_FILE]"; exit 2; }
if [ "$MODE" = live ]; then
  [ -n "$KEY" ] && [ "$CAP" -le 50 ] || { echo "live needs a KEY_FILE and a CAP of at most 50"; exit 2; }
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
  $PY $REPO/scripts/slow_loop_c9.py fake-gateway "$D" > "$D/fake-gateway.log" 2>&1 &
  GW=$!
  for i in $(seq 50); do [ -s "$D/fake-gateway.url" ] && break; sleep 0.2; done
  $PY $REPO/scripts/slow_loop_c9.py prepare "$D" --port "$PORT" --key-file "$D/fake-key.env" --fake-key --gateway-base "$(cat "$D/fake-gateway.url")" --cap "$CAP" || exit 1
else
  $PY $REPO/scripts/slow_loop_c9.py prepare "$D" --port "$PORT" --key-file "$KEY" --cap "$CAP" || exit 1
fi
"$HOST" serve --bind 127.0.0.1:$PORT --installation "$D/installation.json" > "$D/service.log" 2>&1 &
SVC=$!
echo "service pid $SVC${GW:+, fake gateway pid $GW}"
for i in $(seq 50); do "$HOST" status --service http://127.0.0.1:$PORT >/dev/null 2>&1 && break; sleep 0.2; done
echo "== up"
"$HOST" up ev3-base-oak mujoco --service http://127.0.0.1:$PORT --scene apartment-objects --timeout 600 || { tail -n 30 "$D/service.log"; exit 1; }
echo "== goal"
$PY -u $REPO/scripts/slow_loop_c9.py goal "$D" --within-s 90
echo "== goal exit $?"
