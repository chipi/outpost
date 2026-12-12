# outpost-host: the host service and the simulator host

`libs/simhost` (package `outpost_host`) is the simulator host (RFC-0021) and, since C3 of the core
path ([ADR-0040](../../docs/adr/ADR-0040-the-core-path.md) decision 11), the host service: one per
machine, which brings a robot up in one of its environments, places it, and takes it down. Standard
library only in its own code; it imports `runfile` for the installation, the registry and the scene.

## The service

```text
outpost-host serve [--bind 127.0.0.1:8050] [--installation FILE]
```

It reads the installation's `environments` (one entry per robot and environment) and `state`.
Routes, JSON over HTTP:

| Method | Path | Body | Answer |
| --- | --- | --- | --- |
| GET | `/environments` | | this machine's entries: `up`, and for an up one `gate`, `truth`, `referee`, `sockets` |
| POST | `/up` | `{robot, environment, scene?, profile_version?, referee?}` | 202 `{state: starting}`; poll `/status` |
| POST | `/down` | `{robot, force?}` | 202; 409 `goal_running` unless `force` |
| POST | `/place` | `{robot, start?, scene?, force?}` | 202 `{state: placing}`; 409 as `/down`; 422 `cannot_place` |
| GET | `/status` | | `{robots: {R: {state: down/starting/up/placing/failed, reason?, environment?, op?}}, lock}` |

- **Reach.** Loopback by default. Bound beyond it, the service refuses to start without
  `OUTPOST_HOST_TOKEN`, and `up`, `down` and `place` need `Authorization: Bearer <token>`.
  `environments` and `status` stay open. The gate, truth port and referee it starts listen on
  loopback in this version; their reach from another machine is not built.
- **What `up` does.** For the NXT and the EV3 (`mujoco`): the robot's gate program (`backend` in its
  `robot.json`) on MuJoCo at the entry's spawn, `lego-connect` in front, then the referee
  (`lab-nav-server`, started as a program) unless `referee: false`. For the duck (`pollen`): Pollen's
  simulator through the `pollen-duck-sim` kind, `lab-gate`, the referee (run for real in C6: `make
  test-core-path ROBOT=duck ENV=pollen`).
- **Where the old host file's values come from.** The entry's folder is
  `<installation.state>/host/<robot>-<environment>/`; ports are free ones picked at `up`; project
  paths are this repository's; the connector's wheel geometry is measured by the simulator
  (`/api/sim/geometry`); Pollen's checkouts are the installation's `simulators.pollen`
  (`microduck`, `microduck_rl`, optional `cargo_bin`). No host file is written: an up row of
  `/environments` carries the simulator host's own description as `host_json` (the row has it, and
  the addresses, from the moment the simulator is up, before the referee is: `up` stays false), and
  the library's reader (`outpost_host.parse`) reads it. The referee and the runner's courses ask
  there; a duck `place` takes another truth port, so they ask again after one.
- **Scenes.** `scene` is the scene's JSON by content (the service writes the world file under the
  entry's folder) or a path. For the duck (`pollen`) a scene file needs `floors` (slabs: `name`, `cx`,
  `cy`, `hx`, `hy`, `z0`, `z1`, `yaw`) beside the Observatory's `boxes`, which the challenge course
  sends (`outpost_runner.scene.scene_content`); a `place {robot, scene}` restarts in that scene.
- **Placing.** The referee asks for it: `lab-nav-server` is started with `--host-service <this
  service's URL>` (and `OUTPOST_HOST_TOKEN` when one is set), and its `runner.place` posts `/place`
  and polls `/status` until the robot is `up` again (`libs/runner/CONTRACT.md`). The duck's
  `/place` with a start other than its entry's `spawn` (the dock, within 3 mm and 1 mrad) is `422
  cannot_place`; the dock's own pose, or a scene alone, restarts the simulator there.
- **Lock.** Every `up`, `down` and `place` takes the per-machine simulator lock
  (`outpost_host.lock`, the file `scripts/sim-lock` uses), as does the library's `reset` and
  `down`. A job already under `scripts/sim-lock` is recognised by
  `ROBOTICS_LAB_SIM_LOCK_HELD` and does not wait for itself.
- **Shutdown.** On SIGTERM or Ctrl-C the service takes down what it brought up.

## The command line

`outpost-host show | init | reset | down` are the host file's commands (RFC-0021), unchanged apart
from the name (the script `simhost` was renamed; nothing in the Makefile or the tests called it).

## Tests

`tests/test_lock.py` and `tests/test_service.py` (fake drivers, no simulator) run in `make
test-libs`; `make test-simhost-nxt` runs the kinds on real MuJoCo; `make test-core-path` is the
whole path.
