# The simulator host

- There is no host file. The duck's simulator is brought up by the host service
  (`outpost-host serve`; `outpost-host up duck pollen`) from the installation: the `environments`
  entry for `duck` in `pollen` (the service's URL, the spawn pose) and `simulators.pollen` (Pollen's
  `microduck` and `microduck_rl` checkouts, and `cargo_bin`). Its state folder, sockets
  and logs are `<installation.state>/host/duck-pollen/` (the logs are links into memory, gone after
  a restart: `libs/simhost/README.md`, "The disk stays out of a run"); its body server's port is a
  free one picked at `up`. `outpost-host environments` and `outpost-host status` show what is up.
- Pollen is pinned at `094d4bb4` (`robots/duck/sim/pollen-pins.json`). `outpost-host check` lists
  what the checkouts may carry on top (our patch to `scripts/duck-sim`, our scene file).
- `outpost_host.duck_sim()` refuses a `duck-sim` that still has the sudo check, so a runner fails at
  its first reset; the preflight reports it earlier.
- Probe: `robots/duck/sim/probes/sudo_free_down.py` stops the simulator and reads the faillock
  tally: run it only with the simulator unused.

## The lock

`outpost-host lock -- COMMAND` is an exclusive `flock(2)` on `${OUTPOST_SIM_LOCK}`, else
`${XDG_RUNTIME_DIR:-/tmp}/robotics-lab-sim.lock`, and runs the command (exec: its status and signals
are its own). The holder
writes `pid <pid> <command>` into the file. A waiting job prints who holds it and gives up with 75
after `--timeout` / `OUTPOST_SIM_LOCK_TIMEOUT`. A nested one does not wait for itself
(`OUTPOST_SIM_LOCK_HELD`). The host service and the library's `reset` and `down` take the same lock.
Not covered by the lock: a job that starts the simulator by `duck-sim` directly.
`outpost-host lock --path` prints the file.

`scripts/preflight.py` reads `/proc/locks` to see a holder, so it takes nothing.
`libs/simhost/tests/test_lock_command.py` (in `make test-libs`) is the command's own self-test and
needs no simulator.

## Targets (all NOT in CI; each resets the simulator; nobody else may use it)

`make test-core-path ROBOT=duck ENV=pollen` (~10 min),
`test-core-path ROBOT=nxt-shooterbot ENV=mujoco` (~1 min, no Pollen), `sim-gate-scenarios` (~6 min),
`sim-deployed` (~10 min); `ARGS="--only a,b"` picks scenarios.

## A scratch installation

```json
{"installation": 1, "data": "<scratch>/data", "index": "<scratch>/state/index.sqlite", "state": "<scratch>/state",
 "robots": {"duck": {"registration": "<repo>/robots/duck/registration.json"}},
 "environments": [{"robot": "duck", "environment": "pollen", "host": "http://127.0.0.1:<port>", "spawn": [0, 0, 0]}],
 "simulators": {"pollen": {"microduck": "/work/pollen/microduck", "microduck_rl": "/work/pollen/microduck_rl", "cargo_bin": "~/.cargo/bin"}}}
```

Unknown keys are errors (`libs/runfile/src/runfile/installation.py`). The operator's own file
additionally carries `observatory` and `telemetry`; a scratch file leaves them out so a run does not
send telemetry or touch the operator's Observatory.
