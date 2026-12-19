# Migrating a machine to the layout (the operator's)

[ADR-0043](../adr/ADR-0043-where-the-lab-keeps-its-files.md) moves the Observatory's index and
state, Mission Control's state, the deploy folder and the nightly's output under the installation's
`data`. This is the operator's migration: it moves files and restarts services, so nothing in the
repository runs it. Each step has a check before and after; stop at the first check that does not
print what is said.

Order: this machine first; the Mac mini only after its profile store is converted to version 4 and
main is deployed there.

## This machine

Variables for the commands below (the operator's installation, 2026-12-19):

```sh
cd /work/robotics-lab/main && git pull --ff-only          # a checkout with scripts/folders.py
OLD=/work/robotics-lab/state; DATA=/work/robotics-lab/data
INST=~/.config/outpost/installation.json
```

1. **Before: the guard.** The old folders exist and the new ones do not, so the layout refuses
   rather than start the stack on empty folders:

   ```sh
   python3 scripts/folders.py MISSION_CONTROL_STATE; echo "exit $?"
   python3 scripts/folders.py OBSERVATORY_DATA; python3 scripts/folders.py OBSERVATORY_INDEX
   ```

   Expect, for the first, exit 2 and one line naming `/work/robotics-lab/state/control` and
   `/work/robotics-lab/data/state/control`; for the others
   `/work/robotics-lab/data` and `/work/robotics-lab/state/miniview/index.sqlite` (the installation
   names the index). Until the migration, name a folder explicitly (`MISSION_CONTROL_STATE=...`,
   `OBSERVATORY_INDEX_DIR=...`, `--deploy-state ...`) to run anything that needs it.

2. **Record what runs and what the index holds.**

   ```sh
   python3 scripts/deploy.py status --context prod --deploy-state $OLD/deploy
   python3 -c "import sqlite3; print(sqlite3.connect('$OLD/miniview/index.sqlite').execute('select count(*) from runs').fetchone())"
   ```

   Keep both outputs; the second is compared in step 9. (`--context` is the one `deploy.py` uses on
   this machine; `docker context ls` names it.)

3. **Stop every writer of the index and of Mission Control's store:** the deployed stack, and a
   render service or a command that has the index open.

   ```sh
   docker --context prod compose -p robotics-lab stop
   docker --context prod ps --filter label=com.docker.compose.project=robotics-lab --format '{{.Names}}'
   ```

   Expect the second to print nothing. Then `ls $OLD/miniview` must show `index.sqlite-wal` not
   growing, and `cat $OLD/miniview/index.sqlite.service` is the stale marker of the stopped service.

4. **Copy before moving** (the index, the store; about 50 MB and 100 KB):

   ```sh
   mkdir -p ~/.cache/layout-migration-20261219
   cp -a $OLD/miniview/index.sqlite* $OLD/control/mission-control.sqlite* ~/.cache/layout-migration-20261219/
   cp -a $INST $INST.bak-20261219
   ```

5. **Move.** Same filesystem, so each `mv` is a rename; nothing is copied or deleted but the stale
   marker.

   ```sh
   mkdir -p $DATA/index $DATA/state/observatory
   mv $OLD/miniview/index.sqlite $OLD/miniview/index.sqlite-wal $OLD/miniview/index.sqlite-shm $DATA/index/
   rm $OLD/miniview/index.sqlite.service
   mv $OLD/miniview/backup-* $DATA/state/observatory/
   mv $OLD/control $DATA/state/control
   mv $OLD/deploy $DATA/state/deploy
   ls $OLD/miniview                                   # empty: then
   rmdir $OLD/miniview $OLD
   ```

   The nightly's output (do it with the timer idle; `/work/robotics-lab/nightly/tmp` is scratch and
   stays out of `data`):

   ```sh
   mkdir -p $DATA/state/nightly && mv /work/robotics-lab/nightly/20* $DATA/state/nightly/
   rmdir /work/robotics-lab/nightly/tmp /work/robotics-lab/nightly      # refuses, harmlessly, if either is not empty
   ```

6. **Name the new index in the installation** (`state` stays `~/.local/state/outpost`: the host
   service's sockets stay short, and the empty profile store stays with it):

   ```sh
   sed -i 's|/work/robotics-lab/state/miniview/index.sqlite|/work/robotics-lab/data/index/index.sqlite|' $INST
   diff $INST.bak-20261219 $INST                      # exactly the one `index` line
   python3 scripts/folders.py
   ```

   Expect `OBSERVATORY_INDEX=/work/robotics-lab/data/index/index.sqlite`,
   `OBSERVATORY_INDEX_DIR=.../data/index`, `OBSERVATORY_STATE=.../data/state/observatory`,
   `MISSION_CONTROL_STATE=.../data/state/control`, `DEPLOY_STATE=.../data/state/deploy`,
   `NIGHTLY_DIR=.../data/state/nightly`.

7. **Check before restarting:**

   ```sh
   python3 -c "import sqlite3; print(sqlite3.connect('$DATA/index/index.sqlite').execute('pragma integrity_check').fetchone())"   # ('ok',)
   libs/simhost/.venv/bin/outpost-host check
   make check-boundaries
   ```

8. **Deploy main again** (the recorded trees moved, so the deploy exports the tree under the new
   folder; a rollback before it re-exports the previous commit from git). The deploy's own copy of
   the state and its smoke are the check:

   ```sh
   make deploy COMMIT=$(git rev-parse HEAD) DEPLOY_ARGS="--context prod"
   ```

   The line `DEPLOY PASS` ends it; its line `data ... index folder /work/robotics-lab/data/index ...
   control state .../data/state/control` names the new folders.

9. **After:**

   ```sh
   curl -s http://127.0.0.1:8070/api/v1/health; curl -s http://127.0.0.1:8060/health
   python3 -c "import sqlite3; print(sqlite3.connect('$DATA/index/index.sqlite').execute('select count(*) from runs').fetchone())"
   ```

   The run count is the one of step 2 or more; open an old run in the Observatory at
   `http://127.0.0.1:8070/`. Mission Control's page lists its sites and robots as before.

10. **The units** (a separate go; they change live units). The repository's templates render the
    units that run today byte for byte with `--nightly-dir /work/robotics-lab/nightly`; drop it to
    use the layout:

    ```sh
    python3 scripts/nightly/render_units.py --out ~/.cache/layout-migration-20261219/units --pollen-dir /work/pollen
    diff ~/.cache/layout-migration-20261219/units/outpost-nightly.service ~/.config/systemd/user/outpost-nightly.service
    ```

    The live nightly unit differs from the repository's only in its `Description` today. Only when
    the operator says: copy the files over, then `systemctl --user daemon-reload` (the timer fires
    at 02:30; nothing is restarted). Until then the live nightly unit's
    `NIGHTLY_DIR=/work/robotics-lab/nightly` still names the old folder, and the next night creates
    it again.

**Rollback:** stop the stack, move the folders back (`mv $DATA/state/control $OLD/control`, and so
on, the three index files together), `cp -a $INST.bak-20261219 $INST`, deploy the commit recorded in
step 2 with `--index-dir $OLD/miniview --control-state $OLD/control --deploy-state $OLD/deploy`. The
copies of step 4 are the last resort.

## The Mac mini

Not verified: its installation, its paths, its Docker context. Do it after its profile store is
converted to version 4 (OPEN-ITEMS) and main is deployed there. Set the variables to its own; the
steps are the same ones:

```sh
cd <its checkout> && git pull --ff-only
INST=~/.config/outpost/installation.json
python3 scripts/folders.py                 # 1: what the layout says now (read the `index` and `state` lines)
DATA=<its `data`>; OLDINDEX=<the folder of its `index`>; OLDCONTROL=<its Mission Control state>; OLDDEPLOY=<its deploy state>
```

1. Stop its stack (step 3), copy the index and the store (step 4), keep `$INST.bak-<date>`.
2. `mkdir -p $DATA/index $DATA/state/observatory`; move the three `index.sqlite*` files to
   `$DATA/index/`; the backup folders to `$DATA/state/observatory/`; `$OLDCONTROL` to
   `$DATA/state/control`; `$OLDDEPLOY` to `$DATA/state/deploy`. If any of these is on another
   filesystem, `mv` copies: check the size before and after (`du -s`).
3. Edit the installation's `index` to `$DATA/index/index.sqlite`; keep its `state` if its sockets
   need the short path (`outpost-host check` says when a socket path is too long).
4. Check (step 7), deploy (step 8), after (step 9), with the Mac mini's Docker context named by the
   operator in every command: its production engine is not the development one.
5. Its profile store follows `state`: if it moves `state`, move `<state>/profiles` with it, and
   update `robots.<name>.profile` in the installation to the store's new folder.
