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
| GET | `/environments` | | this machine's entries: `up`, and for an up one `gate`, `truth`, `referee`, `sockets`, and `sensors` when a sensor reader runs (below) |
| POST | `/up` | `{robot, environment, scene?, profile_version?, referee?}` | 202 `{state: starting}`; poll `/status` |
| POST | `/down` | `{robot, force?}` | 202; 409 `goal_running` unless `force` |
| POST | `/place` | `{robot, start?, scene?, force?}` | 202 `{state: placing}`; 409 as `/down`; 422 `cannot_place` |
| GET | `/status` | | `{robots: {R: {state: down/starting/up/placing/failed, reason?, environment?, op?, progress?, sensors?}}, lock}` |

- **Reach.** Loopback by default. Bound beyond it, the service refuses to start without
  `OUTPOST_HOST_TOKEN`, and `up`, `down` and `place` need `Authorization: Bearer <token>`.
  `environments` and `status` stay open. The gate, truth port and referee it starts listen on
  loopback in this version. The gate and the referee follow the same rule when a program is bound
  beyond loopback by hand: it does not start without `OUTPOST_HOST_TOKEN`; the gate's `hello`
  carries the token (`params.token`) and, until it has, refuses every method but `robot.stop`; the
  referee wants `params.token` in every request. The service passes the token it was started with
  to the programs it starts, in their environment, never as an argument; the navigator is not
  given it. Loopback stays open.
- **What `up` does.** For the NXT and the EV3 (`mujoco`): the robot's gate program (`backend` in its
  `robot.json`) on MuJoCo in the world the `up` names, at its start (`starts`, RFC-0048),
  `outpost-connect` in front, then the referee (`outpost-runner referee`, started as a program)
  unless `referee: false`. For the duck (`pollen`): Pollen's simulator through the `pollen-duck-sim`
  kind, `outpost-gate`, the referee (run for real in C6: `make test-core-path ROBOT=duck
  ENV=pollen`).
- **Where the old host file's values come from.** The entry's folder is
  `<installation.state>/host/<robot>-<environment>/`; ports are free ones picked at `up`; project
  paths are this repository's; the connector's speeds and wheel geometry are its profile's
  (`localisation.odometry`, RFC-0044 step 4a); Pollen's checkouts are the installation's `simulators.pollen`
  (`microduck`, `microduck_rl`, optional `cargo_bin`). No host file is written: an up row of
  `/environments` carries the simulator host's own description as `host_json` (the row has it, and
  the addresses, from the moment the simulator is up, before the referee is: `up` stays false), and
  the library's reader (`outpost_host.parse`) reads it. The referee and the runner's courses ask
  there; a duck `place` takes another truth port, so they ask again after one.
- **Scenes.** `scene` is the scene's JSON by content (the service writes the world file under the
  entry's folder) or a path. For the duck (`pollen`) a scene file needs `floors` (slabs: `name`, `cx`,
  `cy`, `hx`, `hy`, `z0`, `z1`, `yaw`) beside the Observatory's `boxes`, which the challenge course
  sends (`outpost_runner.scene.scene_content`); a `place {robot, scene}` restarts in that scene.
  The referee names a scene sent by content by a checksum of its canonical JSON
  (`runfile.scenefile.content_id`: `scene-` and 16 hex digits of the sha256, sorted keys, no
  spacing): its runs, the Observatory's copy of the scene and `evaluator_scene` carry that id, so
  the same content is the same scene and another content is another, whatever the sender called it.
- **Placing.** The referee asks for it: `outpost-runner referee` is started with `--host-service <this
  service's URL>` (and `OUTPOST_HOST_TOKEN` when one is set), and its `runner.place` posts `/place`
  and polls `/status` until the robot is `up` again (`libs/runner/CONTRACT.md`). The duck's
  `/place` with a start other than its world's start for it (the dock, within 3 mm and 1 mrad) is `422
  cannot_place`; the dock's own pose, or a scene alone, restarts the simulator there.
- **The truth port's token** (ADR-0022) is made per `up` and given to the gate program's truth
  server and to the referee, in their environment, at launch. `/environments` never carries it,
  for any caller: a test or a tool that must read a LEGO robot's truth asks the referee
  (`runner.truth`). The duck's body server takes no token (Pollen's code), so its truth address is
  open and the navigator's connections to it are counted.
- **A reader during a placement.** While the simulator is restarted (`placing`) the row of
  `/environments` keeps its `gate`, `truth`, `sockets` and `referee` (a place keeps the ports and
  the gate's path, and the referee is the same process), says `up: false` and `restarting: true`:
  they answer again when the entry is `up`, and a reader (STOP, a truth read) waits for that
  instead of finding none. A `failed` entry has no addresses.
- **Progress.** While `up` or `place` works, the robot's `/status` row has `progress`: `{phase,
  try?, of?, step}`, what the driver last told (`Job.report`: the duck's `restarting the
  simulator`, try n of 6, `checking that the duck stands at its dock`, `starting outpost-gate`; the
  LEGO robots' gate program and connector; the referee). `step` moves with every report. A caller's
  wait is per step: the referee gives a placement up only when `step` has not moved for
  `navapi.PLACE_STALL_S` (a restart's own bound, 420 s, and a minute), not after one bound for the
  whole; a service that reports nothing is waited for that bound from the start. Mission Control
  shows the step on the robot's card.
- **Lock.** Every `up`, `down` and `place` of an entry that starts a simulator takes the
  per-machine simulator lock (`outpost_host.lock`), as does the library's `reset` and `down`. A
  person's or an agent's job takes it with `outpost-host lock -- COMMAND` and is recognised by
  `OUTPOST_SIM_LOCK_HELD`: it does not wait for itself. The file is `$OUTPOST_SIM_LOCK`, else
  `${XDG_RUNTIME_DIR:-/tmp}/robotics-lab-sim.lock`. A `real` entry starts none (its driver says
  `starts_simulator = False`), so it takes no lock and comes up while another job holds it.
- **`real` entries (DUCK-BRINGUP.md N1 and N2, built).** The `real` driver starts nothing and
  talks to nothing; it gives the addresses the installation's `robots.<robot>.connections` name,
  by the `backend` of the robot's `robot.json` (`nxt-web`: `nxt-gate`, `ev3-gate`: `ev3-gate`,
  both host:port; `robotd`, the duck's: `duck-gate`, the path of a Unix socket). `up` is refused
  `no_connection` when the gate is not named. The row's `gate` is that address and has no `truth`.
  When the installation also names the sockets a navigator is given (`<nxt|ev3|duck>-robot` and
  `-depth`, and the duck's `duck-map`: the link's forwards, or an operator-run `outpost-connect`
  in front of the brick; paths), the row has a `host_json` of the kind `real` (`{host, kind:
  "real", robot, sockets: {gate, robot, depth, map?}}`: no truth, no simulator, no state to
  restart) and the service starts the referee beside it, as for a simulator, with `--gate` the
  duck's gate or the LEGO connector's robot socket (which relays `gate.*`), no truth token and no
  placement (`cannot_place`: the operator's hand). With only the gate named the robot is up with
  its gate and no referee, as before. `down` stops the referee; a restarted service adopts the
  entry (the driver is stateless: the installation says where the robot is). The LEGO robots'
  connector is the operator's: the driver does not start `outpost-connect` for a real brick (an
  open decision).
- **Shutdown.** On SIGTERM or Ctrl-C the service takes down what it brought up.
- **Adoption.** A service that died hard (SIGKILL, a crash) leaves its entries' programs running.
  The next `serve` looks at each entry's folder before it answers: `host.json` (the driver's, with
  the host's description and the truth token, mode 0600, written before the programs start) and
  `up.json` (the service's, written when the entry is up) say what was started, and the pid files
  where it is. An entry that was up, with every program still the program its pid file names
  (the command line is checked, a pid can be reused), is **adopted**: state `up`, addresses and
  referee restored, taken down or placed as any other. Anything else it left, a half-started entry
  or an up one with a program gone, is **stopped**; a pid file whose process is not its program is
  never signalled, and its record goes. Both are said in the service's log.
- **The sensor reader.** A `real` entry whose robot's merged profile (the `real` variant) has a
  sensor that names a sensor page (`sensors.<id>.sensor`, RFC-0043) whose page has a `driver` has
  libs/sensor's reader started beside its gate by `up` (`outpost-sensor serve --device <the page's
  driver> [--serial <the unit's>] --gate <the robot's gate> --name <robot> --ws-port 0
  --control-port 0 --recordings-port 0 --state <entry>/reader --address-file
  <entry>/outpost-sensor.address.json`; its pid and log `outpost-sensor-<robot>.pid` and `.log` in
  the entry's folder; a program, never an import; no simulator lock, and no setting: the maker's
  defaults). The page and the unit are found by `runfile.sensorreaders` (the catalogs and the
  installation's `units`); a setting on the reader then needs the Workshop to hold the robot's
  gate lease; watching and recording do not (libs/sensor `CONTRACT.md`, "The lease rule on a
  robot"). `up` waits up to 30 s for the
  address file and the control seam (`hello` contract 1, `streams.list`). **A reader that cannot
  start does not fail the robot** (a default chosen by the agent, 2026-12-22, ADR-0042's second
  amendment of that date): the robot is up and its row says `sensors: {<robot>: {<name>: {name,
  state: "failed", reason}}}`, also for a profile whose sensors name no unit on their port, a unit with
  no serial (the reader would guess the device), a page in no catalog or in two, or more than
  one sensor with a driver (one reader per robot is
  built; none is picked by guess). A started reader's row is `{name, ws, control, recordings,
  recordings_dir, device: {maker, model, serial}, contract, unit: {label, serial, model, page}}`:
  `unit` is the Workshop's unit behind the reader (`runfile.sensorreaders`: the units file's unit
  on the robot's port; `model` is the sensor page's name, null when it has none), for Mission
  Control's camera card (RFC-0042 W3). A failed row carries `unit` too when the failure came after
  the unit was found (no serial, a reader that would not start), and none when it came before (no
  unit on the port, two, no units file, a page in no catalog, two sensors); an adopted row's is
  looked up again, as the record keeps none. A robot with no such sensor has no
  `sensors` and its answers are byte for byte what they were. A simulated entry never gets a real
  reader. `down` stops the reader (SIGTERM, SIGKILL after the grace, only if its command line
  names `outpost-sensor` and this entry's address file) and removes the address file. `up.json`
  gains `reader` only when one runs (or failed): a restarted service adopts the entry if that
  reader is still the pid file's process, its address file names that pid and its control seam
  answers `hello`, **even when the driver lists no program of its own** (`Real` lists none), and
  otherwise stops the entry whole; a failed reader's row is kept in the record and adopted as it
  was. The registration's old temporary `reader` switch and the fake it started are gone (it is
  refused, saying where it went). Not built: the reader's recording handed to the runner
  (`TruthCopy.add_part`); more than one reader per robot; the profile's `driver` settings (open,
  RFC-0043's amendment of 2026-12-22).
- **The simulated camera's face.** For a simulated robot whose profile (the `sim` variant) names a
  sensor page that has a driver, and only for a host kind that has a camera socket and
  a truth (the duck's), `up` also starts `outpost-runner face --robot <robot> --host-service <this
  service>` (the runner's venv; a program, never an import; pid and log `face.pid` and `face.log` in
  the entry's folder; `OUTPOST_INSTALLATION` like the referee's; no truth token, none is needed) after
  the reader and before the referee, and waits up to 30 s for the host's camera socket to answer
  seam 7's `hello`; it fails the `up` at once, with the face's own `outpost-runner face:` line, when
  the process exits first. The row then has `face: {socket}`; the referee and a batch course read
  it and serve no camera of their own (`runner.hostsession.face_of`), the navigator being handed the
  face's socket. Not started for a `real` entry, for an entry whose `referee` says `truth: false`,
  or for a robot with no such sensor: its row has no `face`, no file is written, and the referee serves
  the camera from a thread as it always did. `up.json` gains `face` only when one runs; a
  restarted service adopts the entry only if that face is still the pid file's process and its
  socket answers `hello`. A `place` leaves the face running (it reads the truth again after the
  simulator restarts). The LEGO kinds have no camera socket, so no face (step 4 as built).

## The command line

`outpost-host` has one command per thing the service does, and one for the lock. The clients
call the service of the installation's entry for the robot, else `http://127.0.0.1:8050` (`--service
URL` names another); the token, when the service has one, is `$OUTPOST_HOST_TOKEN`.

| Command | Does |
| --- | --- |
| `outpost-host serve [--bind HOST:PORT]` | the service |
| `outpost-host environments` | each robot and environment of the machine, up or down, and where |
| `outpost-host up ROBOT ENVIRONMENT [--scene FILE] [--no-referee] [--stepped]` | brings it up and waits; `--stepped`: on one simulated clock (RFC-0062, the NXT in `mujoco` only) |
| `outpost-host place ROBOT [--start x,y,yaw] [--scene FILE]` | restarts the simulator at a start pose |
| `outpost-host down ROBOT [--force]` | takes it down |
| `outpost-host status` | per robot its state, and who holds the lock |
| `outpost-host lock [--timeout S] -- COMMAND` | runs COMMAND under the simulator lock (exit 75: not free in time) |

There is no host file: `outpost-host show | init | reset | down`, `$ROBOTICS_LAB_HOST` and
`scripts/sim-lock` were retired with it (W3, 2026-12-13). A tool that needs the simulator that is up
(`outpost-gate`, the duck's probes) calls `outpost_host.running()`, which reads the service's
`/environments`.

## Tests

`tests/test_lock.py`, `tests/test_lock_command.py` and `tests/test_service.py` (fake drivers, no
simulator) run in `make test-libs`; `make test-host` runs the kinds on real MuJoCo; `make
test-core-path` is the whole path.

## The disk stays out of a run

A program that drives or simulates a robot writes from the loop that does it, and on a shared machine
a busy disk can hold one write up for seconds. The duck's control program stood still that way and
the duck fell (2026-12-29). So, for every robot and every simulator:

| What is written | Where it goes | Kept |
| --- | --- | --- |
| The text log of each program the host service starts | memory (`outpost_host.memlog`), through a link at its usual path | until the machine restarts |
| A run's recording, log and trail | the disk, on a thread of its own (`runfile.behind`) | yes |
| The gate's event log | the disk, on a thread of its own (`robotgate.LateLog`): the gate logs a STOP before it stops | yes |

`memlog` uses the first memory file system with room (`runfile.scratch`), `OUTPOST_SCRATCH` over it,
and a plain file when there is none. A new program is started with its log opened through
`memlog.at`. Not covered: a navigator's `payload.log` in a run's folder is on the disk (it is written
at the start and the end), and a real robot's own programs log on the robot.

Others met the same and did the same. LinkedIn's servers stopped for 4 to 11 s in the writes of their
own logs and moved them to memory
([2016](https://engineering.linkedin.com/blog/2016/02/eliminating-large-jvm-gc-pauses-caused-by-background-io-traffic)).
ROS 2 lists logging and disk access among what a control loop must not wait for, and hands data to
another thread ([design notes](https://design.ros2.org/articles/realtime_background.html),
[realtime_tools](https://docs.ros.org/en/jazzy/p/realtime_tools)). PX4 and its simulators wait for
each other, so a slow machine makes a run slow and not wrong
([simulation](https://docs.px4.io/main/en/simulation/index)); ours do so on the simulated clock
(RFC-0062), the duck's simulator does not yet.
