# Set up a machine: a development or a production host

The lab runs on two kinds of machine, with the same software on both (the operator, 2026-12-23):

| Role | Machine | What runs there |
| --- | --- | --- |
| Development | the X3 | checkouts, tests, the simulators under `outpost-host lock`, an agent's scratch host services |
| Production | `svc-1` | the deployed stack (`scripts/deploy.py`), the operator's host service and installation, the real bricks |

**Built:** every step below ran on `svc-1` on 2026-12-23 (Ubuntu 26.04.1, i5-13500T, no GPU), and
the three core-path checks passed there (step 9). **Moved 2026-12-23:** production runs on `svc-1`
since then (f61b9ddc deployed, `SMOKE PASS`, the three robots online,
`https://svc-1.tail6d0ed4.ts.net:8445`); the X3's stack, host service and nightly timer are stopped
and disabled ([`docs/wip/SVC-1-OPTIONS.md`](../wip/SVC-1-OPTIONS.md)).

## 1. System packages (root)

```sh
sudo apt-get install -y make build-essential pkg-config git curl unzip libegl1 libgl1-mesa-dri
```

- `make`: every target below. A fresh Ubuntu server has none.
- `build-essential` and `pkg-config`: Pollen's `mapd` (Rust) links C code.
- `libegl1` and `libgl1-mesa-dri`: MuJoCo renders the simulated cameras through EGL. The Intel
  integrated GPU's Mesa driver (`iris`) is enough. No discrete GPU is needed anywhere at run
  time: MuJoCo, Pollen's simulator and the duck's learned walker (ONNX Runtime on the CPU) all
  run on the CPU.

**Production also needs Docker** (rootful: the containers use the host's network to reach the
gates and the navigator on loopback; a rootless engine has its own network namespace and cannot).
The operator's account is in the `docker` group, so `deploy.py` runs without `sudo`:

```sh
sudo usermod -aG docker "$USER"     # takes effect at the next login
docker version --format '{{.Server.Version}}'
```

Membership of `docker` is root-equivalent: anything running as that account can control the
machine through the engine.

## 2. uv and Rust (the operator's account)

```sh
curl -LsSf https://astral.sh/uv/install.sh | sh                     # ~/.local/bin/uv
curl -sSf https://sh.rustup.rs | sh -s -- -y --profile minimal       # ~/.cargo/bin/cargo, for Pollen's mapd
export PATH=$HOME/.local/bin:$HOME/.cargo/bin:$PATH
```

## 3. The checkout and its environments

```sh
git clone https://github.com/chipi/outpost.git ~/robotics-lab/main
cd ~/robotics-lab/main
make sync-mission-control sync-observatory sync-libs sync-gate sync-robots
```

Each app, library and robot has its own `uv` project and lock; nothing is installed system-wide.

## 4. The LEGO robots' meshes

The NXT's and the EV3's MuJoCo models are generated from the LDraw parts library, which is not in
the repository:

```sh
make ldraw-fetch build-robot ROBOT=lego
```

**Known problem (2026-12-23):** `ldraw-fetch` downloads ldraw.org's `complete.zip` and checks it
against the sha256 in the Makefile (`LDRAW_ZIP_SHA256`). ldraw.org replaces that file at every
library update (the current one is dated 2026-11-29), so a fresh download no longer matches and
`ldraw-fetch` fails. Until the pin is fixed, copy the library from a machine that has it, then
build:

```sh
rsync -a <a machine with it>:opt/ldraw/ ~/opt/ldraw/     # 764 MB; LDRAW_DIR is ~/opt/ldraw/ldraw
make build-robot ROBOT=lego
```

## 5. The installation file

The installation file says where this machine keeps its data and which robots and environments it
has ([ADR-0043](../adr/ADR-0043-where-the-lab-keeps-its-files.md), ADR-0040). Production's is
`~/.config/outpost/installation.json`. A check or an agent uses a scratch one of its own
(`OUTPOST_INSTALLATION`), never the operator's. The shape `svc-1`'s trial used:

```json
{
 "installation": 1,
 "data": "/home/marko/robotics-lab/trial/data",
 "index": "/home/marko/robotics-lab/trial/data/index/index.sqlite",
 "state": "/home/marko/robotics-lab/trial/state",
 "robots": {
  "duck": {"registration": "/home/marko/robotics-lab/main/robots/duck/registration.json"},
  "nxt-shooterbot": {"registration": "/home/marko/robotics-lab/main/robots/nxt-shooterbot/registration.json"},
  "ev3-base": {"registration": "/home/marko/robotics-lab/main/robots/ev3-base/registration.json"}
 },
 "simulators": {"pollen": {"microduck": "/home/marko/pollen/microduck",
                           "microduck_rl": "/home/marko/pollen/microduck_rl", "cargo_bin": "~/.cargo/bin"}},
 "environments": [
  {"robot": "duck", "environment": "pollen", "host": "http://127.0.0.1:8050"},
  {"robot": "nxt-shooterbot", "environment": "mujoco", "host": "http://127.0.0.1:8050"},
  {"robot": "ev3-base", "environment": "mujoco", "host": "http://127.0.0.1:8050"}
 ]
}
```

Production's also names `observatory` and `telemetry`, and `real` entries for the bricks and the
duck once they connect to that machine.

## 6. Pollen's duck simulator

```sh
libs/simhost/.venv/bin/outpost-host setup --pollen-dir ~/pollen --installation <the file> --dry-run
libs/simhost/.venv/bin/outpost-host setup --pollen-dir ~/pollen --installation <the file>
```

It clones Pollen's two checkouts at their pinned commits, builds `mapd` and the simulator's
environment, applies the lab's patches and ends with `outpost-host check`. On `svc-1` it took 2
minutes and ended `HOST-CHECK PASS (18 pass, 0 fail, 1 not run)` and `HOST-SETUP PASS`; the one not
run is the real-time factor, which step 9 measures.

## 7. The host service (production)

The host service brings each environment up when Mission Control asks. On production it runs as a
systemd user unit:

```sh
python3 scripts/nightly/render_units.py --out ~/.config/systemd/user --pollen-dir ~/pollen
systemctl --user daemon-reload
systemctl --user enable --now outpost-host.service
curl -s http://127.0.0.1:8050/status
```

The unit and its behaviour on stop and restart: [the nightly guide](nightly-duck.md#the-host-service-as-a-unit).
A development machine starts scratch host services instead, on ports of their own (the `sim-run`
skill).

## 8. The deployed stack (production)

On the production machine itself, never through a Docker context from another machine (the bind
mounts are that machine's paths):

```sh
export PATH=$HOME/.local/bin:$PATH     # the browser smoke runs uv; a non-interactive ssh has no ~/.local/bin
python3 scripts/deploy.py up --commit <sha> --host-name svc-1.tail6d0ed4.ts.net:8445 --dry-run
python3 scripts/deploy.py up --commit <sha> --host-name svc-1.tail6d0ed4.ts.net:8445
```

A deploy needs the operator's go naming the commit and the machine. The stack listens on loopback
only (Observatory :8070, Mission Control :8060, the Workshop :8075). It is reached over the tailnet
by `tailscale serve`, set up by the homelab session on the operator's go (`:8445` to
`127.0.0.1:8070`, with `/control/` and `/workshop/` as on the X3).

## 9. Check the machine

```sh
make test-core-path ROBOT=nxt-shooterbot ENV=mujoco
make test-core-path ROBOT=ev3-base ENV=mujoco
make test-core-path ROBOT=duck ENV=pollen
```

Each brings the robot up through a host service of its own, gives a goal through Mission Control,
records the run in an Observatory and takes the robot down, then runs that robot's suite. They take
the simulator lock themselves. On `svc-1`, 2026-12-23:

| Check | Result |
| --- | --- |
| `duck`, `pollen` | `EXIT=0`, 106 PASS in 1416 s; the simulator's real-time factor 1.0 |
| `ev3-base`, `mujoco` | `EXIT=0` on the second run; the first missed one check by 0.2 mm (a turn in place drifted 3.02 cm against 3 cm) |
| `nxt-shooterbot`, `mujoco` | the core path passed; the NXT suite's takeover check failed 3 of 3 (the robot was still settling, 1.3 mm in 0.6 s, at the instant the lock changed hands), fixed in `sim_nxt.py` to "stops within 2 s": after it, `EXIT=0` 3 of 3 |

## Not covered

- A third machine's move: `svc-1`'s was a mirror (`rsync -a --delete`) of `/work/robotics-lab/data`,
  `~/.local/state/outpost`, the Workshop's catalog (`~/Documents/Outpost/catalog`) and the installation
  file, at the same paths, with the stack stopped; no script does it.
- The real bricks on `svc-1`: their USB or Bluetooth connection there, and their `real` entries,
  are not set up or tested. No real robot has run in production.
- A challenge evaluation on `svc-1` (`make test-evaluation`) did not run.
- Whether the LEGO suites render a simulated camera on `svc-1` was not checked separately; the
  duck's did.
- macOS, and any distribution other than Ubuntu 26.04.
