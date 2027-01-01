# The simulator targets in CI and at night

**Status: installed on this machine 2026-12-15** (the operator's go, W10 of
[`OPEN-ITEMS.md`](../wip/OPEN-ITEMS.md)): `outpost-nightly.timer` enabled, `outpost-host.service`
enabled and running, the user manager lingering.

## What runs where

| Targets | Where | Why there |
| --- | --- | --- |
| `test-core-path ROBOT=nxt-shooterbot ENV=mujoco`, `test-core-path ROBOT=ev3-base ENV=mujoco` | GitHub Actions, job `sim-lego` in `.github/workflows/ci.yml` | MuJoCo is a locked Python dependency of the projects; nothing else is needed |
| `test-core-path ROBOT=duck ENV=pollen` | this machine, nightly | Pollen's simulator, its checkouts and a Rust toolchain are the operator's |
| the same three with `VERIFY=1` (RFC-0046 CAT-5) | this machine, nightly | each passing run rewrites the robot's `verified-<env>.json` and `verified` block; CI never does |

The LEGO job exists because the C2b change broke `test-core-path ROBOT=ev3-base ENV=mujoco` and
nobody saw it until a later run.
It uses the repository's own targets, the same ones a person runs, with the LDraw meshes the unit
job already fetches (cached by the hash in the Makefile). A test that prints `SKIP` fails the job:
the meshes are the robots.

## The nightly run

`scripts/nightly/nightly-sim.sh` runs `make test-core-path ... VERIFY=1` for `nxt-shooterbot` and
`ev3-base` on MuJoCo and for `duck` on Pollen's simulator, one after the other: the core path,
then the robot's scenarios. Never `real`. It ends 0 only when every target did and no
registration was refused.

- **What VERIFY=1 leaves.** The night runs `VERIFY=1 VERIFY_OUT=$NIGHTLY_DIR/<date>/verified`, so
  a passing target puts its summary and a copy of its registration (the `verified` block set,
  its profile an absolute path) under `$NIGHTLY_DIR/<date>/verified/<robot>/`, and **never writes
  into the checkout**: the unit's checkout stays as it was
  (`scripts/test_nightly.py` asserts its `git status --porcelain` is unchanged after a run). The
  night never commits, adds, stashes or resets either. It prints `NIGHTLY CHANGED (not committed;
  in <folder>)` for each record it left, `NIGHTLY STATE <robot> <env> <draft|verified|stale>` for
  every environment as the registry reads it (tonight's record where there is one, else the
  checkout's registration), and `NIGHTLY STALE <robot> <env>` for each stale one. To adopt a
  record, copy it over `robots/<robot>/` and commit it. A simulator that failed tonight has no
  record and reads from the checkout against today's profile, so a changed profile shows as stale
  beside the target's `FAIL`; `real` can only be stale, and only the operator can verify it
  again. Stale alone does not fail the unit: the last line is `NIGHTLY SIM PASS (n stale)`.
- **The payload check.** After the three targets the night runs `make test-core-path
  ROBOT=ev3-base-oak ENV=mujoco ARGS="--only payload --payload-out $NIGHTLY_DIR/<date>/payload"`
  (RFC-0039 R7): the kit variant's four cases against its vanilla body in one scenario, after the
  core path's five stages. Its record, `payload/ev3-base-oak/payload-check.json`, goes to the
  night's folder and is reported as `NIGHTLY CHANGED` like the verified records; a FAIL,
  MARGINAL or inconclusive verdict is a record, not a failed night. The variant's own
  `VERIFY=1` core path is not in the night (its environment is `draft`, as the Track3r's).
- **How the result reaches the operator.** There is no notification beyond this machine: the
  line above in `$NIGHTLY_DIR/<date>/nightly.log`, the same lines in the unit's journal
  (`journalctl --user -u outpost-nightly.service -e`), and a failed unit (`systemctl --user
  --failed`) when a target failed, the load guard skipped the night or a registration was refused.

- **Its own installation, state and ports.** Each target builds a temporary installation, state
  folder and free ports in its own scratch folder (`corepath.Stack`); the script points
  `TMPDIR` at `$NIGHTLY_TMP` (default `$NIGHTLY_DIR/tmp` when `NIGHTLY_DIR` is set, else
  `~/.cache/robotics-lab-nightly`: never under `data`). It never reads or
  writes `~/.config/outpost` or `~/.local/state/outpost`, and unsets `OUTPOST_INSTALLATION`.
- **Its scratch folder is on a tmpfs when the machine has one with room** (`/dev/shm`, else
  `/run/user/<uid>`, at least 2 GiB and 20000 inodes free): a full run needs under 100 MB, and
  on a shared disk the simulator stalled (W7). `OUTPOST_SCRATCH=<folder>` names another
  root, `OUTPOST_SCRATCH=disk` keeps the `TMPDIR`.
- **The lock.** Both targets run under `outpost-host lock`, which the Make targets take
  themselves, so a night waits for the operator's own simulator job rather than stopping it.
- **The load guard.** The duck's checks are timing-bound; the limit is a 1-minute load under 8.
  The script waits up to 30 minutes for the load to fall below it and otherwise ends 75
  (`EX_TEMPFAIL`) without starting anything: a skipped night is a failed unit, never a green one.
  `LOAD_MAX` and `LOAD_WAIT_S` change it for one run, not the unit.
- **Logs** are `$NIGHTLY_DIR/<date>/nightly.log` and one log per target
  (`test-core-path-<robot>.log`). Nothing is uploaded.
- **What the machine did** is in `busy.jsonl` beside them, one line a second
  (`scripts/nightly/busy.py`): each processor's load, and for each thread of the simulated robot how
  long it waited for a processor though it could run. `python3 scripts/nightly/busy.py read
  <busy.jsonl>` names the worst seconds and what ran beside them; the night prints five as `NIGHTLY
  BUSY`. It decides nothing. The times are UTC.
- **A failed target's recordings** and its programs' logs are copied to `kept/`, since the scratch
  folder is removed. The control loop's rate is in each run (`loop_hz`, `loop_missed`): `missed`
  counts ticks whose own work took too long, so a low rate without it is a loop that woke late.

`scripts/nightly/nightly-sim.sh --dry-run` prints the plan and the guard's reading and starts
nothing. `make test-makefile` runs `scripts/test_nightly.py`, which pins the guard (a loaded
machine runs nothing, exactly 8 is not below 8, a failing target fails the night, a stale reading is
named, the night never commits) with a stub `make` and a stub for the registry's reading.

## Installing the timer (the operator)

The units are templates (`scripts/nightly/*.service.in`): `render_units.py` writes them with this
checkout's path and Pollen's folder, and touches nothing else (ADR-0043). The nightly's output goes
to `NIGHTLY_DIR`, else the installation's `<data>/nightly`; `--nightly-dir` writes it into the
unit.

```sh
python3 scripts/nightly/render_units.py --out ~/.config/systemd/user --pollen-dir /work/pollen
systemctl --user daemon-reload
systemctl --user enable --now outpost-nightly.timer
systemctl --user list-timers outpost-nightly.timer
```

To run it once by hand, and to read the result:

```sh
systemctl --user start outpost-nightly.service
journalctl --user -u outpost-nightly.service -e
```

To remove it: `systemctl --user disable --now outpost-nightly.timer`, then delete the
two files from `~/.config/systemd/user`.

The user manager must keep running when nobody is logged in for a night run
(`loginctl enable-linger <user>`; on this machine it is).

## The host service as a unit

`outpost-host.service` (from `scripts/nightly/outpost-host.service.in`) runs `outpost-host serve` on
127.0.0.1:8050 with the machine's installation, so the deployed Mission Control can bring this
machine's entries up. On stop it takes down what it brought up; on a restart it adopts what still
runs (ADR-0040 amendment 4).

```sh
python3 scripts/nightly/render_units.py --out ~/.config/systemd/user --pollen-dir /work/pollen
systemctl --user daemon-reload
systemctl --user enable --now outpost-host.service
curl -s http://127.0.0.1:8050/status
```

## Not covered

The Docker targets (`test-integration`, the image tests) are not part of either run, and a nightly
run does not report to anything but the journal and its logs: a red night is seen by looking.
The duck's `outpost-host check` is not in the script; it needs the policy file the first `duck-sim up`
fetches.
