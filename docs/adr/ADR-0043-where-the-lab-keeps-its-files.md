# ADR-0043 — Where the lab keeps its files: one root, `data`, with fixed names under it

**Status:** Accepted, 2026-12-19, by the operator, with the eight decisions below as he gave them.
Amends the folder defaults of [ADR-0009](ADR-0009-index-and-lifecycle.md) and
[ADR-0012](ADR-0012-docker-read-only-data.md) (the index and the state folder), and
[RFC-0044](../rfc/RFC-0044-simulator-and-real-values.md) section 4.3 (the models folder gets a
default). **Date:** 2026-12-19 **Built:** steps 1 to 7 of the proposal (no behaviour change), on
main (built on branch `f-layout`, on main 2026-12-19). **Done 2026-12-20:** the migration of this
machine (step 8, [the guide](../guides/migrate-the-layout.md)); the lab does not run on the Mac
mini, so step 9 has nothing to move. The nightly's units installed the same day (the guide's step 10).

## Context

The lab's folders were named in six places that did not agree: the installation file (`data`,
`index`, `state`, `models`), the Makefile (`/work/robotics-lab/state/miniview`, `.../control`,
`.../data`), the compose files (the same three as defaults), `scripts/deploy.py` (`DEFAULTS`, the
same again plus `.../deploy`), `nightly-sim.sh` and its unit (`/work/robotics-lab/nightly`), and 59
files with a path of one machine in a script, a probe or a docstring. The Observatory's index and
its videos shared one folder, `state/miniview`, because compose mounts one folder; `miniview` is a
name from before ADR-0041. Mission Control's `--state` defaulted to `state` in the working
directory. `check.py` fell back to `~/.local/state/outpost`.

## Decisions

The operator accepted all eight recommendations of the proposal (2026-12-19):

1. **The root is `data`.** Its `runs`, `scenes`, `evaluations`, `models`, `index` and `state` sit
   under it at fixed names. No new root key.
2. **A separate `state` key stays**, defaulting to `<data>/state`. It is the host service's folder
   (pids, logs, Unix sockets, whose path is limited to about 108 bytes) and the profile store
   (`<state>/profiles`, as before). Only the host service's sockets stay short and outside.
3. **The index and the Observatory's videos live in separate folders:** `<data>/index/index.sqlite`,
   and `<data>/state/observatory` for the render service's videos and backups. The deployed
   Observatory mounts only the index folder.
4. **`miniview` is renamed in folder names only.** The run format's topics (`/miniview/run`) and the
   page contract (`window.miniview`) keep it.
5. **The nightly's output goes to `<data>/nightly`** (its scratch stays out of `data`).
6. **A small script, `scripts/folders.py`, gives the Makefile, `nightly-sim.sh` and `viewers.sh`
   their paths** from the installation. The Makefile names no path of a machine; a target that needs
   a folder stops with what to name, and every other target (CI has no installation) is untouched.
7. **The systemd units become rendered templates** (`scripts/nightly/*.service.in`,
   `scripts/nightly/render_units.py`). Touching the live units needs the operator's go each time:
   the script writes files into a folder it is given and never runs `systemctl`.
8. **This machine migrates first; the Mac mini after its profile store is converted to version 4.**
   (2026-12-20: the lab does not run on the Mac mini, the operator; nothing there to migrate.)

## The layout

`runfile.layout` has one function per folder; every program asks it. A key the installation names
wins.

| Folder | Function | Default |
| --- | --- | --- |
| runs, scenes, evaluations | `runs`, `scenes`, `evaluations` | `<data>/runs`, `<data>/scenes`, `<data>/evaluations` |
| learned models | `models` | the installation's `models`, else `<data>/models` |
| the index | `index`, `index_dir` | the installation's `index`, else `<data>/index/index.sqlite` |
| host service, profile store | `host`, `profiles` | `<state>/host`, `<state>/profiles`; `state` is the installation's, else `<data>/state` |
| the checkout's programs | `observatory`, `control`, `deploy` | `<data>/state/observatory`, `control`, `deploy` |
| the nightly's output | `nightly` | `<data>/nightly` |

The checkout's programs' folders follow `<data>/state` always, not the installation's `state`: that
key stays the host service's (decision 2). Scratch (`OUTPOST_SCRATCH`, `TMPDIR`, `TEST_TMP`, the
nightly's own scratch), the simulator lock and Pollen's and the link's caches are not in it and
never default into `data` (the tmpfs exhaustion of 2026-12-14). The environment's overrides
(`OBSERVATORY_DATA`, `OBSERVATORY_INDEX`, `OBSERVATORY_STATE`, `MISSION_CONTROL_STATE`,
`NIGHTLY_DIR`) stay with the programs that read them.

## No behaviour change

An installation that names every folder, as the operator's does (`data`, `index`, `state`), resolves
to the paths it did before: `libs/runfile/tests/test_layout.py` resolves every folder for a copy of
its shape and compares each with the rule of origin/main. Defaults change only where nothing was
named:

- the index and the host and profile folders default under `data` where the installation names none
  (before: an error);
- the navigator's `--models` is the default `<data>/models` only when that folder exists (never a
  path that is not there);
- Mission Control's `--state` has no relative default; Observatory's render service, the Makefile,
  `deploy.py` and `nightly-sim.sh` take theirs from the layout;
- **the paths the Makefile, `deploy.py` and compose files wrote for the Observatory's state, Mission
  Control's state and the deploy folder** (`/work/robotics-lab/state/{miniview,control,deploy}`) are
  no longer defaults. A default folder that is not there, while the old default beside the data
  folder (`<parent of data>/state/{miniview,control,deploy}`, `<parent of data>/nightly`, the old
  index path) is, is refused in one line naming both paths and the migration guide
  (`layout.Unmigrated`): a stack never starts on empty folders that look like lost ones. Until the
  migration a command on this machine names the folder it means (`OBSERVATORY_INDEX_DIR`,
  `MISSION_CONTROL_STATE`, `--deploy-state`). The deployed stack keeps running as it is until it
  is deployed again.

## The hard-coded paths

Fixed: the 10 `scripts/stabilize` scripts and the duck's probes (they read the checkout from
`__file__`, the data from `runfile.catalog.default_data()`, the duck's profile from
`runfile.registry.profile_file`), the Makefile, both compose files, `deploy.py`, the nightly's
script and units, `viewers.sh`, `sim_deployed.py`, `explore_batch.sh` (it hands the navigator the
data folder, which the navigator never reads from the installation), the docstring examples and the
current guides. Left: `docs/wip` and `docs/history` (history),
`libs/runner/tests/fixtures/old-pass-duck-ch1.json` (recorded data, not read as a path), and the
paths outside `/work/robotics-lab` that these scripts name (`/work/pollen`, `/work/microduck-nav*`).

## Consequences

- One place says where a folder is; a second machine names its `data` and, if its sockets would be
  too long, its `state`.
- The profile store follows `state`, as before. On this machine `state` stays
  `~/.local/state/outpost`, so the (empty) store stays there; the proposal's step of moving it was
  dropped.
- The deployed Observatory's compose file reads `OBSERVATORY_INDEX_DIR`; `deploy.py` also sets
  `OBSERVATORY_STATE` to the same folder for a rollback to a commit with the older compose file.
- `docker compose` on the compose files needs the variables (`${VAR:?}`); `make` and `deploy.py`
  give them.
- Not decided here: that the index can be rebuilt from the runs (not verified): the migration copies
  it first.

## Alternatives considered

A new root key (`lab`) so `data` keeps meaning records only (rejected by decision 1); everything
under the root with no `state` key (the socket-length limit, and backups of records without logs); a
per-folder key for every folder (six places to agree again); leaving the Makefile's paths and a
`.env` (a path of a machine in the repository).
