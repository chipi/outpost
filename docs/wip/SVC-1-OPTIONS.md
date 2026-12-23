# Outpost on svc-1: the options

**Status:** decided 2026-12-23: option A (the operator, recorded in agentic-ai-homelab's ADR-0016,
9b0f919: Outpost is the only stack that moves from the X3, in wave 1, after the trial, each step
with the operator's go). **Moved 2026-12-23** (the operator's go): f61b9ddc deployed on `svc-1`
(`SMOKE PAGES PASS`, `SMOKE PASS`), the data mirrored with the stack stopped (both sqlite stores
identical by sha256), `outpost-host.service` and `outpost-nightly.timer` enabled there with linger,
the duck, NXT and EV3 up and online, `https://svc-1.tail6d0ed4.ts.net:8445` by homelab's
`tailscale serve`. On the X3 the stack is stopped (not removed: `docker compose -p robotics-lab
start` is the rollback) and both units are disabled. The
operator's direction (2026-12-23): the X3's GPU is broken; all production services move to
`svc-1`, and the X3 is for development only.

`svc-1`: Dell OptiPlex 7010, i5-13500T (14 cores, 20 threads, 35 W), 64 GB, 512 GB NVMe, Ubuntu
26.04.1, Docker 29.10.2 (rootful), tailnet `svc-1` (100.108.94.75), no GPU.

## 1. What production is today

On the X3, one host, by design (AGENTS.md core model, ADR-0040):

| Part | How it runs | How it is reached |
| --- | --- | --- |
| Observatory, Mission Control, Workshop | three containers, project `robotics-lab`, the host's network (`scripts/deploy.py`) | 127.0.0.1:8070, :8060, :8075, loopback only |
| The host service (`outpost-host serve`) | native, from a checkout | HTTP on loopback; Mission Control asks it for `up` |
| The LEGO robots' gates and MuJoCo (NXT, EV3) | native, started by the host service | TCP on 127.0.0.1 |
| The duck's simulator (Pollen's `body_server`) and its gate | native, started by the host service | Unix sockets in `<state>/host/duck-pollen/sim/`, mounted into Mission Control read-only |
| The referee (the navigator API) | native, started by the host service | TCP 127.0.0.1:8061 |
| The LEGO connector, real bricks | native | USB or Bluetooth to the brick |
| Data | `/work/robotics-lab/data` (5.0 GB: runs, evaluations, `index/index.sqlite`, `state/control/mission-control.sqlite`), `~/.local/state/outpost` (72 MB: profiles, recordings, host state) | files |

**What needs a GPU: nothing at run time.** Checked 2026-12-23:

- MuJoCo for the NXT and EV3: the CPU.
- Pollen's duck simulator: plain MuJoCo on the CPU (about 10 % of a core, 45 MB, while idle).
- The duck's learned walker: ONNX Runtime with `CPUExecutionProvider` (`robots/duck/src/duck/plugins/learned.py:274`).
- Training is the DGX's (ADR-0028), not production's.

**Not checked:** whether the simulated cameras' rendering works without a GPU. MuJoCo can render
with EGL on Mesa's software driver, or with OSMesa, but slower. Also not measured: the
simulators' real-time factor on the T-series CPU. A run under 0.95 has no verdict (`RTF_LOW`).

## 2. The options

### A. Everything on svc-1, on one host (recommended)

The whole of section 1's table moves, unchanged in shape. The core path stays one host, so it
needs no ADR-0040 change.

- **Takes:**
  - a checkout and `uv` on svc-1;
  - `outpost-host setup` (it clones Pollen's checkouts and builds their venvs);
  - an installation file for svc-1's paths;
  - the host service as a systemd user unit (on the X3 it is started by hand);
  - the data copied with the stack stopped (rsync, then sqlite's backup command for the two
    stores);
  - `scripts/deploy.py up` run on svc-1.
- **Code changes:**
  - none for reaching the Observatory: `tailscale serve` on svc-1 (`:8445` to `127.0.0.1:8070`, as
    on the X3), added by the homelab session in the move window. The containers stay on loopback.
    The URL becomes `https://svc-1.tail6d0ed4.ts.net:8445`, with `/control/` and `/workshop/` as
    today;
  - the host service's unit file in the repo;
  - the recipes.
- **First, a trial that changes nothing in production:** on svc-1, from a checkout, run
  `make test-core-path` for `nxt-shooterbot` and `ev3-base` in `mujoco` and `duck` in `pollen`,
  and one challenge evaluation. This measures the real-time factor and proves the cameras render.
  If either fails, A needs a fix before the move: software GL, or fewer robots up at once.
- **Breaks:** nothing in the design. Real bricks need their USB or Bluetooth at svc-1. If the
  bricks are not near it, real-robot runs stay a development matter on the X3 (they have never
  run in production: AGENTS.md, Known gaps).
- **Work:** about a day of agent work, plus the operator's go for each step on svc-1 (installs,
  the copy, the deploy, stopping the X3's stack).

### B. Mission Control and the Workshop on svc-1; robots and simulators on the X3

- **Over the tailnet, these calls would go to the X3:**
  - the host service's `up` and `down` (HTTP: can bind to the tailnet);
  - each LEGO gate (TCP: same);
  - the referee at :8061 (TCP: same);
  - the duck's gate and its sockets (Unix sockets: they need a TCP form, a forwarder or the gate
    listening on TCP);
  - the Workshop's sensor readers.
- **This is an ADR-0040 change.** Today the core path is one host and its addresses are loopback.
  B needs:
  - remote addresses in the installation file;
  - authentication on every one of those services, which have none today because loopback is
    the boundary;
  - a TCP form of the duck's sockets.
- **STOP:** STOP would also travel over the network. A network cut between svc-1 and the X3 would
  leave a goal running with STOP unable to reach it. The gates' own stop on a stale lease has to
  be shown before that is acceptable. It is a safety review for the real robots (rule 6).
- **And it keeps the X3 in production,** against the operator's direction.
- **Work:** an ADR, the authentication, the socket forwarding, the safety review: several days.
- **Not recommended.**

### C. Only the Observatory on svc-1

The robots, the simulators and Mission Control stay on the X3; svc-1 shows the runs.

- **Copying runs to svc-1** (rsync on a timer, or after each run ends):
  - the live view (`watch`, following a run as it grows) lags by the copy period or is lost;
  - the run index is svc-1's own, rebuilt from the copies.
- **A shared mount** (NFS or SMB of the X3's data folder): the index's sqlite over a network
  file system is unsafe, so the index would have to stay local.
- **The Observatory reading over the tailnet** from an Observatory on the X3: that is two
  Observatories.
- **Keeps the X3 in production,** and moves the least-loaded part only.
- **Work:** a day for the copy, more to keep the live view. Not recommended.

### D. Always-on parts on svc-1, simulators on the X3 only while working

This is B and C together: the costs of both, and the X3 stays production whenever a simulated run
is wanted. Not recommended while A is possible.

## 3. Recommendation

**A, after its trial.** It is the operator's direction (all production on svc-1, the X3 for
development) and keeps the core path as designed: only the host changes. The trial's two
unknowns, the real-time factor and camera rendering on the CPU, are cheap to measure, and they are
the only reasons A could fail.

## 4. What the operator decides

1. A, B, C or D.
2. For A: whether the trial on svc-1 can start (it installs `uv`, a checkout and Pollen's
   checkouts under the operator's account on svc-1; no Docker change).
3. Where the real bricks connect: to svc-1 (USB or Bluetooth there), or real runs stay on the X3
   as development.
4. The URL, and a window for the move. The X3's production stack is stopped only after svc-1's
   passes its smoke, with the operator's go.
