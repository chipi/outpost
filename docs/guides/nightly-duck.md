# The simulator targets in CI and at night

**Status: written 2026-12-14, not installed.** The files exist in the repository; nothing has been
enabled on this machine. The operator installs the timer (W10 of
[`OPEN-ITEMS.md`](../wip/OPEN-ITEMS.md)).

## What runs where

| Targets | Where | Why there |
| --- | --- | --- |
| `sim-nxt`, `sim-ev3`, `test-core-path` for `nxt-shooterbot` and `ev3-base` | GitHub Actions, job `sim-lego` in `.github/workflows/ci.yml` | MuJoCo is a locked Python dependency of the projects; nothing else is needed |
| `sim-duck`, `test-core-path` for `duck` | this machine, nightly | Pollen's simulator, its checkouts and a Rust toolchain are the operator's |

The LEGO job exists because the C2b change broke `sim-ev3` and nobody saw it until a later run.
It uses the repository's own targets, the same ones a person runs, with the LDraw meshes the unit
job already fetches (cached by the hash in the Makefile). A test that prints `SKIP` fails the job:
the meshes are the robots.

## The nightly run

`scripts/nightly/duck-nightly.sh` runs `make sim-duck` and `make test-core-path ROBOT=duck
ENV=pollen`, one after the other, and ends 0 only when both did.

- **Its own installation, state and ports.** Each target builds a temporary installation, state
  folder and free ports in its own scratch folder (`corepath.Stack`); the script points
  `TMPDIR` at `$NIGHTLY_DIR/tmp` (default `/work/robotics-lab/nightly/tmp`). It never reads or
  writes `~/.config/outpost` or `~/.local/state/outpost`, and unsets `OUTPOST_INSTALLATION`.
- **Its scratch folder is on a tmpfs when the machine has one with room** (`/dev/shm`, else
  `/run/user/<uid>`, at least 2 GiB and 20000 inodes free): a full run needs under 100 MB, and
  on a shared disk the simulator stalled (W7). `ROBOTICS_LAB_SCRATCH=<folder>` names another
  root, `ROBOTICS_LAB_SCRATCH=disk` keeps the `TMPDIR`.
- **The lock.** Both targets run under `outpost-host lock`, which the Make targets take
  themselves, so a night waits for the operator's own simulator job rather than stopping it.
- **The load guard.** The duck's checks are timing-bound; the limit is a 1-minute load under 8.
  The script waits up to 30 minutes for the load to fall below it and otherwise ends 75
  (`EX_TEMPFAIL`) without starting anything: a skipped night is a failed unit, never a green one.
  `LOAD_MAX` and `LOAD_WAIT_S` change it for one run, not the unit.
- **Logs** are `$NIGHTLY_DIR/<date>/nightly.log` and one log per target. Nothing is uploaded.

`scripts/nightly/duck-nightly.sh --dry-run` prints the plan and the guard's reading and starts
nothing. `make test-makefile` runs `scripts/test_nightly.py`, which pins the guard (a loaded
machine runs nothing, exactly 8 is not below 8, a failing target fails the night) with a stub
`make`.

## Installing the timer (the operator)

The unit files hold absolute paths for this machine (`/work/robotics-lab/main`, Pollen's checkouts
in `/work/pollen`); edit them first if either moved.

```sh
mkdir -p ~/.config/systemd/user
cp scripts/nightly/robotics-lab-duck-nightly.service scripts/nightly/robotics-lab-duck-nightly.timer \
   ~/.config/systemd/user/
systemctl --user daemon-reload
systemctl --user enable --now robotics-lab-duck-nightly.timer
systemctl --user list-timers robotics-lab-duck-nightly.timer
```

To run it once by hand, and to read the result:

```sh
systemctl --user start robotics-lab-duck-nightly.service
journalctl --user -u robotics-lab-duck-nightly.service -e
```

To remove it: `systemctl --user disable --now robotics-lab-duck-nightly.timer`, then delete the
two files from `~/.config/systemd/user`.

The user manager must keep running when nobody is logged in for a night run
(`loginctl enable-linger <user>`); that is the operator's choice, and not made here.

## Not covered

The Docker targets (`test-integration`, the image tests) are not part of either run, and a nightly
run does not report to anything but the journal and its logs: a red night is seen by looking.
The duck's `host-check` is not in the script; it needs the policy file the first `duck-sim up`
fetches.
