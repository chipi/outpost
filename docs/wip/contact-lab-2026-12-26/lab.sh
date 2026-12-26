#!/usr/bin/env bash
# Contact lab (milestone A, 2026-12-26): three arms, interleaved per scene per repeat, the first arm rotating per repeat; one private host service per arm.
# rotating per repeat; one private host service per arm; no --keep-up (one simulator per shard at a time).
#   odo   a detached worktree of 476851fb, no flags       candB duck-candidate-a at 7e99151f (layer_m 1.0) with --nav-fix low-reach,arc-room,sweep-guard
# both on the copy of Pollen's microduck (robotd v2)
# usage: lab.sh OUT K0 K1      (a finished cell is skipped, so a cut-off shard is started again as it was)
set -u
OUT=${1:?OUT}; K0=${2:-1}; K1=${3:-3}
SCENES=${SCENES:-"26:3 25:2"}
LOAD_MAX=${LOAD_MAX:-1000}
ARMS=(odo14 candC candCpair)
declare -A REPO=([odo14]=/home/marko/.cache/claude-tmp/claude-1000/-work-robotics-lab-main/6b1d1355-86cc-4a55-8f70-fe9f499fdc21/scratchpad/night/wt-odo14 [candC]=/work/robotics-lab/main/.claude/worktrees/lab-candC [candCpair]=/work/robotics-lab/main/.claude/worktrees/lab-candCpair)
declare -A MICRODUCK=([odo14]=/home/marko/.cache/rls/pollen-v2/microduck [candC]=/home/marko/.cache/rls/pollen-v2/microduck [candCpair]=/home/marko/.cache/rls/pollen-v2/microduck)
RL=/work/pollen/microduck_rl
mkdir -p "$OUT"
SCR=$(mktemp -d -p /home/marko/.cache/rls cl-XXXX)
export TMPDIR=$SCR
declare -A URL SVC INST
declare -A PORTS=([odo14]=19110 [candC]=19111 [candCpair]=19112)
declare -A FLAGS=([odo14]="" [candC]="--nav-fix low-reach,arc-room,sweep-guard" [candCpair]="--nav-fix low-reach,arc-room,sweep-guard")
for a in "${ARMS[@]}"; do
  URL[$a]=http://127.0.0.1:${PORTS[$a]}
  mkdir -p "$SCR/$a/state" "$SCR/$a/service-data" "$SCR/$a/gate-data" "$OUT/$a/data-$K0"
  INST[$a]=$SCR/$a/installation.json
  cat > "${INST[$a]}" <<EOF
{"installation": 1, "data": "$OUT/$a/data-$K0", "index": "$SCR/$a/state/index.sqlite", "state": "$SCR/$a/state",
 "simulators": {"pollen": {"microduck": "${MICRODUCK[$a]}", "microduck_rl": "$RL", "cargo_bin": "$HOME/.cargo/bin"}},
 "environments": [{"robot": "duck", "environment": "pollen", "host": "${URL[$a]}"}],
 "robots": {"duck": {"registration": "${REPO[$a]}/robots/duck/registration.json"}}}
EOF
done
load1() { cut -d' ' -f1 /proc/loadavg; }
echo "lab $(date -Is): reps $K0-$K1 scenes: $SCENES scratch $SCR load $(cut -d' ' -f1-3 /proc/loadavg)"
for a in "${ARMS[@]}"; do echo "arm $a: $(git -C "${REPO[$a]}" rev-parse HEAD) ${URL[$a]} microduck ${MICRODUCK[$a]}"; done

stop_services() {
  for a in "${ARMS[@]}"; do
    if [ -n "${SVC[$a]:-}" ]; then
      "${REPO[$a]}/libs/simhost/.venv/bin/outpost-host" down duck --service "${URL[$a]}" --timeout 120 || \
        "${REPO[$a]}/libs/simhost/.venv/bin/outpost-host" down duck --service "${URL[$a]}" --force --timeout 120
      kill -TERM -- "-${SVC[$a]}" 2>/dev/null; sleep 3; kill -KILL -- "-${SVC[$a]}" 2>/dev/null
    fi
  done
  rm -rf "$SCR"
}
trap stop_services EXIT

for a in "${ARMS[@]}"; do
  (cd "${REPO[$a]}" && OBSERVATORY_DATA=$SCR/$a/service-data OUTPOST_GATE_DATA=$SCR/$a/gate-data \
     exec setsid "${REPO[$a]}/libs/simhost/.venv/bin/outpost-host" serve --bind "${URL[$a]#http://}" --installation "${INST[$a]}") \
     > "$OUT/host-$a-$K0.log" 2>&1 &
  SVC[$a]=$!
done
for a in "${ARMS[@]}"; do
  for _ in $(seq 60); do curl -fsS "${URL[$a]}/environments" > /dev/null 2>&1 && break; kill -0 "${SVC[$a]}" 2>/dev/null || { cat "$OUT/host-$a-$K0.log" >&2; exit 2; }; sleep 1; done
  curl -fsS "${URL[$a]}/environments" > /dev/null || { echo "lab: the service of $a did not answer" >&2; exit 2; }
done

# processes of a stopped duck under this shard's scratch that are not a service (the services are setsid, their pgid is their pid)
leftovers() {
  local a=$1 pids pid
  pids=$(ps -eo pid=,pgid=,args= | awk -v s="$SCR/$a/" -v svc="${SVC[$a]}" 'index($0, s) && $2 != svc && $0 !~ /awk/ {print $1}')
  for pid in $pids; do
    [ "$pid" = "$$" ] && continue
    echo "LEFTOVER $a pid $pid: $(tr '\0' ' ' < /proc/$pid/cmdline 2>/dev/null | cut -c1-160)"
    kill -TERM "$pid" 2>/dev/null
  done
}

run() {
  local k=$1 a=$2 c=$3 s=$4
  ls "$OUT/$a/rep$k/ch$c-s$s"/run-*/result.json > /dev/null 2>&1 && { echo "=== rep $k $a ch$c-s$s already done"; return; }
  local waited=0
  until awk -v l="$(load1)" -v m="$LOAD_MAX" 'BEGIN{exit !(l<m)}'; do sleep 20; waited=$((waited + 20)); done
  local l0; l0=$(cut -d' ' -f1-3 /proc/loadavg)
  echo "=== rep $k $a ch$c-s$s $(date +%T) load $l0"
  (cd "${REPO[$a]}" && OUTPOST_INSTALLATION=${INST[$a]} "${REPO[$a]}/libs/runner/.venv/bin/outpost-runner" challenge "$c" --runs 1 --seed "$s" --depth-impairment "$s" ${FLAGS[$a]} \
    --robot duck --environment pollen --host-service "${URL[$a]}" --data "$OUT/$a/data-$K0" --out "$OUT/$a/rep$k")
  local rc=$? l1; l1=$(cut -d' ' -f1-3 /proc/loadavg)
  echo "RUN_EXIT=$rc rep $k $a ch$c-s$s load $l1"
  printf '%s\t%s\t%s\t%s\t%s\t%s\t%s\n' "$k" "$a" "ch$c-s$s" "$(date -Is)" "$l0" "$l1" "$rc" >> "$OUT/loads-$K0.tsv"
  leftovers "$a"
}
for k in $(seq "$K0" "$K1"); do
  first=$(( (k - 1) % 3 ))
  order=("${ARMS[$first]}" "${ARMS[$(( (first + 1) % 3 ))]}" "${ARMS[$(( (first + 2) % 3 ))]}")
  for cs in $SCENES; do
    for a in "${order[@]}"; do run "$k" "$a" "${cs%%:*}" "${cs##*:}"; done
  done
done
echo ALLDONE
