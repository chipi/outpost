# Deploying the platform (phase 5 item 4c)

The Observatory, Mission Control and the Workshop, one origin, from a named commit (the Workshop
since 2026-12-21: the operator, "We should by default start all 3 apps"). **Built in code and in
`make test-deploy` (stand-ins, no Docker); the three were deployed to `svc-1` on 2026-12-23 and
2026-12-24 (`DEPLOY PASS`, the handovers of those days), with no real reader behind the Workshop.**
`scripts/deploy.py` is the whole procedure; the `make` targets wrap it. It
replaces `make stack-up` for the machine that runs the robot: that target builds whatever the
checkout holds under the tag `local`, gives Mission Control no robot, and leaves a solo Observatory
project holding the port.

**Where it runs from (2026-11-24):** `~/deploy/robotics-lab`, a checkout of `main` that is only
pulled (`git pull --ff-only`), never edited: the X3's rule is that deploys never come from `/work`.
It holds the duck's generated meshes (`robots/duck/meshes`, ignored by git) and its own
Observatory venv (`make observatory-sync`) for the smoke. Until the X3's maintenance window, a
deploy must not build new image layers on the X3 (the homelab's NEXT_STEPS): deploy a commit
whose images exist, and check the build output says `CACHED`. A staging engine of its own is
planned ([PROD-ON-X3.md](PROD-ON-X3.md), [STAGING-CUTOVER.md](STAGING-CUTOVER.md)).

## The one-line commands

```bash
make deploy COMMIT=<sha>            # build it, replace what runs, record it, run the smoke
make deploy-dry COMMIT=<sha>        # the same, printed: nothing is done
make deploy-rollback                # deploy the commit that ran before the current one
make deploy-smoke                   # the smoke alone, against what runs now
scripts/deploy.py record --commit <sha>   # say what runs now was built from <sha> (no container touched)
```

`scripts/deploy.py --help` lists the flags (`--project`, `--viewer-port`, `--control-port`,
`--installation`, `--tokens`, ...). The defaults are the deployed stack's: project `robotics-lab`,
the Observatory on 8070, Mission Control on 8060, the Workshop on 8075 (`--workshop-port`), the data
and state folders of the Makefile, `~/.config/robotics-lab/installation.json`.

There is no default commit. A deploy names what it deploys: a sha, or a ref that resolves to one.
The files come from `git archive <sha>` into `<deploy-state>/trees/<sha12>` (default
`/work/robotics-lab/state/deploy`), never from the working tree, and stay there; the images are
`observatory:<sha12>`, `mission-control:<sha12>` and `workshop:<sha12>`, so nothing is built over
the tag `local`.

## What a deploy does

1. Resolves the commit, prints the project name and what it will use.
2. Exports the commit's files, writes the overlay (below) next to the record, and checks it with
   `docker compose config`.
3. Builds the three images. The running stack is untouched until now.
4. Takes down the solo Observatory project (`observatory`) if it runs: after the build, so the
   viewer is down only for the switch.
5. `docker compose up -d --wait`: the three containers healthy.
6. Writes the commit to `<deploy-state>/<project>.json` (`current`, and the one before it as
   `previous`). `rollback` reads this.
7. The smoke: the health checks (the Workshop has none of its own: `/api/v1/catalogs`), Mission
   Control through the Observatory's address, `/lib/` served by both, what `GET /tokens` says
   against what the deploy asked for, and the pages in headless Chromium (the Observatory's 3D page,
   Mission Control's page from `/control/` and from its own port, the robot page of each robot, the
   Workshop's inventory page at `/workshop/` and its app switcher's three links, the newest run's
   watch page) with no console error and no failed request. The Workshop's part (with the
   Observatory's health listing `alive` in `record_kinds`, below): `/workshop/` and
   `/workshop/api/v1/sensors` through the Observatory once for each host name (below), sent to
   `127.0.0.1` with that name as the Host header, and a foreign Host on `/workshop/` refused with
   403. It ends `SMOKE PASS` or `SMOKE FAIL`, and the deploy `DEPLOY PASS` or `DEPLOY FAIL` (exit 0
   or 1).

A deploy that fails its smoke leaves the stack up and recorded, and says so; `make deploy-rollback`
returns to the one before it. A rollback leaves out the checks of the one origin, because the
commit it goes back to may predate the proxy; the tokens check stays, so a commit that does not
know `actions` fails it instead of starting with no tokens.

`up` copies the sqlite state the containers migrate before it starts the new ones: Mission Control's
store (`mission-control.sqlite`, schema migrated at start) and the Observatory's index
(`index.sqlite`), by sqlite's backup API (consistent while the old container runs), into
`<deploy-state>/state-copies/<project>/<sha12>/`, `<sha12>` being the commit that wrote them.
`rollback` stops the stack, puts back the copy of the commit it returns to, and says what that
drops: everything written to the store and the index since the copy (the run files stay). The state
it replaced is kept in the copy folder of the commit being left, so nothing is lost for good. A
rollback to a commit with no copy says so and leaves the state as it is; an older Mission Control
refuses a store whose schema is newer than it knows. The profile store (`<state>/profiles`, files, no
schema) is copied the same way into `profiles/` of that folder and is never put back: a rollback
leaves the live store as it is, and the copy is for the operator to read or restore by hand
(operator, 2026-12-16: copy, no restore).

The first deploy has nothing to roll back to. Before it, say what runs now was built from
`36670fb` (`scripts/deploy.py record --commit 36670fb`); a rollback then rebuilds that commit with
the same overlay.

## The overlay

`deploy.py` writes a compose file over the repository's three (`scripts/deploy.py --dry-run`
prints it). The repository's files stay as they are for `make stack-up`.

| What | Why |
| --- | --- |
| The three containers on the host's network, 127.0.0.1 only, published ports reset | The navigator API is TCP on the host's loopback (`127.0.0.1:8061` in the installation file): a bridged container cannot reach it. With the host's network the file's addresses mean the same inside as outside. |
| `OBSERVATORY_CONTROL=http://127.0.0.1:<control port>` | The Observatory proxies Mission Control at `/control/` (RFC-0024 step 3). |
| `OBSERVATORY_WORKSHOP=http://127.0.0.1:<workshop port>` and `OBSERVATORY_HOSTS` | The Observatory forwards `/workshop/` to the Workshop and checks the Host (and a POST's Origin) itself, because the Workshop sees only the forwarder: it answers `127.0.0.1:<port>`, `localhost:<port>` and each name in `OBSERVATORY_HOSTS`, see "The Workshop's host names" below. |
| The Workshop: `outpost-workshop serve --port <workshop port>`, its container's mounts: the installation file (read only), `layout.workshop` (the state folder, read write, made at the deploy), the folder of a `units` file outside it (read write), the private catalog (read write), each of `catalogs` (read only), the `gateway`'s `key_file` when there is one (the file alone, read only; refused, a dry run too, when missing, not mode 0600 or stricter, or not the deploying user's); `OUTPOST_INSTALLATION` and `HOME` | The Workshop reads the installation by the same paths. No data folder and no recordings folder: it reads a unit's runs through the Observatory's API (the installation's `observatory`). The private catalog is the installation's `catalog`, else the Workshop's own default folder (`outpost_workshop.catalogs.default_private_folder`, the function the Workshop uses, worked out on the host and passed as `--catalog`, so the container never computes a documents folder); if that is not a folder on this machine the deploy, a dry run too, refuses: start the Workshop once here, or name `catalog` in the installation. The dry run prints which one it used and why. A catalog folder named but missing is not mounted and is said. |
| The installation file, read only, at its own path; `HOME` as the host's | `~` in the file means the same path inside. |
| Each robot's gate: the socket's folder when nothing else that is a socket lives there, else the socket alone, else nothing | The container reaches the robot only through the gate (RFC-0017). |
| A robot with a `pollen` environment: the host service's sockets folder `<state>/host/<robot>-pollen/sim/`, read only, made at the deploy, mounted whether the robot is up or not | A robot brought up after the deploy is reached without a deploy: the folder is the same directory across every up and down (the host service and duck-sim only unlink and bind files in it), so the mount follows. A socket connects through a read only mount. The folder holds the robot's own sockets beside the gate's (`duck-a.sock`, `-config`, `-updater`, `-tof`, `-map`, `-camera`): Mission Control can reach them and does not use them. The truth is the body server's TCP port, and the truth token is in the slot folder above (`up.json`), which is not mounted: nothing the navigator must not have (ADR-0022) is in the folder. A gate of its own folder would close the first part; it is not built. |
| A robot with a `mujoco` environment: nothing | Its gate is `host:port` on the host's network. |
| Each robot's registration folder, read only | The description and the meshes. |
| The profile store `<state>/profiles`, read write, made if missing | Mission Control saves versions. |
| Under the same UID | `MISSION_CONTROL_UID` and `MISSION_CONTROL_GID`, and `WORKSHOP_UID` and `WORKSHOP_GID`, are the deploying user's: the private catalog is a git checkout the Workshop writes to (Promote), and its files stay the operator's. |
| No data folder, no index in Mission Control | It reads runs only through the Observatory's API (RFC-0024 question 5). |
| Health checks on the configured ports | The images' own name 8070, 8060 and 8075. |

### The Workshop's host names

The Observatory's `/workshop/` answers a request only when its `Host` header is one of the
Observatory's own addresses: `127.0.0.1:<port>`, `localhost:<port>`, and `OBSERVATORY_HOSTS`
(comma-separated `host:port`). The deploy sets `OBSERVATORY_HOSTS` to the netloc of the
installation's `observatory` URL, if there is one, and each `--host-name NAME:PORT` (repeatable,
validated as host:port). A POST's `Origin` is checked against the same list, by its netloc, so the
string must be the one a browser shows. The list is recorded in the deploy state (`hosts`, or
`"none"`) and `rollback` and `smoke` reuse it; the dry run and the smoke print it. With no name
beyond loopback the deploy **warns** and goes on: `/workshop/` then answers only on this machine.

**Since 2026-12-23 production is on `svc-1`** (the operator's move, [SVC-1-OPTIONS.md](SVC-1-OPTIONS.md)):
`https://svc-1.tail6d0ed4.ts.net:8445` proxies to `http://127.0.0.1:8070` there, and the deploy is
`deploy.py up --commit <sha> --host-name svc-1.tail6d0ed4.ts.net:8445`, run on `svc-1`. The rest of
this section is the X3's, as measured when it was production.

On the X3 the Observatory was reached through `tailscale serve`:
`https://omarchy.tail6d0ed4.ts.net:8445` proxies to `http://127.0.0.1:8070`. The name to give is
`--host-name omarchy.tail6d0ed4.ts.net:8445` (or the installation's `observatory` set to that URL).
**Measured 2026-12-22**, after the first three-app deploy (b4c290e6, `DEPLOY PASS`, `SMOKE PASS`),
with only that name and loopback listed, by curl to `https://omarchy.tail6d0ed4.ts.net:8445` with
`Origin: https://omarchy.tail6d0ed4.ts.net:8445`: `GET /workshop/api/v1/sensors` answered 200; a
`POST` to the same GET-only route reached the Workshop (its own 405); the same `POST` with
`Origin: https://evil.example` was refused here, 403. So the Host arrives in an accepted form. Which
form (the name with its port, or rewritten to `127.0.0.1:8070`) was not logged; both are accepted,
so no name without its port is listed. Seen once and not reproduced: the very first `GET /` through
the tailnet answered 501, and the next eight 302, as on loopback (unexplained).

**A known limit:** a Workshop page loaded over https from another machine cannot open the
reader's `ws://127.0.0.1:<port>` face: it is mixed content, and the address is the wrong machine.
That is the open remote-entrance item of [ADR-0042](../adr/ADR-0042-one-sensor-viewer.md) decision
4. The mount gives the Workshop's pages and API remotely; the live streams stay on the same
machine.
Since 2026-12-21 a unit's page says so instead of showing a dead viewer: opened at a non-loopback
address while the reader's `ws` or `recordings` is loopback, it mounts no viewer, opens no replay and
shows a notice that names both addresses; the controls that go through the API keep working.

### What differs from `make stack-up` for the Workshop

The Workshop serves on loopback only (`--host` refuses any other address) and answers only a
loopback `Host`, so a bridged container behind a published port could never be reached.
`apps/workshop/compose.yml` is therefore on the host's network too (`make stack-up` runs it on
`127.0.0.1:8075`), and a bridged Observatory in `make stack-up` cannot reach it: `/workshop/` is
wired by the deploy only. The Workshop also ends cleanly on SIGTERM (a handler in `cli.py`, with
`apps/workshop/tests/test_sigterm.py`): as a container's first process it would otherwise ignore
`docker stop` and be killed after the grace period.

### Rotating or revoking the Workshop's vision key

The deploy mounts the installation's `gateway.key_file` into the Workshop's container as a single
file (`scripts/deploy.py`, `workshop_mounts`), and the Workshop reads it on each call. What that
means on the host (Docker's rule for a bind mount of one file; not run on this machine):

- **Renaming a new file over the old one** (`mv new.key vision.key`) puts a new inode at the path.
  The container keeps the mount of the old inode, so it goes on using the old key until the container
  is recreated (a deploy `up` that recreates the Workshop service, or `--force-recreate` for it).
  Writing the new content into the same file in place keeps the inode and the container sees it at
  once.
- **Deleting the file** does not stop a running container: it still holds the file it was given. The
  next `up` refuses (the deploy checks that the key file is there, mode 0600 and the deploying
  user's), which is the only thing the deletion does.
- **Revoking is done in LiteLLM**, not on this machine: delete or block the key there. That stops
  every holder of it, a running container included, on its next call. To rotate: make the new key in
  LiteLLM, put it in the file, recreate the Workshop container, check a call, then revoke the old
  key in LiteLLM.

A rollback to a commit that has no `apps/workshop/compose.yml` deploys the two apps it has: the
overlay and the smoke leave the Workshop out (the service would have no image to build), and the
recorded hosts are dropped.

Tokens (RFC-0024 question 4): `--tokens auto` (the default) turns on `actions` when the state
folder holds an active token, and otherwise says so and runs with none, because Mission Control
refuses to start with tokens required and none made. Make the first with
`docker compose -p <project> exec mission-control mission-control token create --client page`, then
deploy again. The page asks for the token when an action is refused; STOP never needs one.

**An installation change needs `scripts/deploy.py up` again, not a container restart.** The overlay
is computed from the installation when `up` runs: the gate socket (or the sockets folder) of each
robot and the folder of each registration are mounted from what the file names then. A robot already
in the installation needs no deploy to be brought up or down, and a new gate socket in a folder
already mounted is seen at once; a container restart is needed only for a gate socket mounted alone
(a robot file, or a gate whose folder holds other sockets). A robot added to the installation
after a deploy has no mount, so a restart of the container reads the new file and finds the robot's
registration folder missing (2026-12-15: `nxt-shooterbot` and `ev3-base` added, the container
restarted, and Mission Control exited nine times until `up` mounted the folders). Since 2026-12-16
a robot Mission Control cannot read is listed offline with the reason (`offline_reason`: the
registration it could not find) and the others are served, but it stays offline until `up` runs
again.

## The reader that writes runs (RFC-0042, V5b, step 9)

**Not started by the deploy.** Nothing in `scripts/deploy.py`, the compose files or the Makefile starts
a sensor reader (`grep` of the three, 2026-12-22): the Workshop's readers run on the host, started by
hand, and the Workshop only asks them (the host service's per-robot readers, `libs/simhost`, have no
runs folder and write plain files). Start one so that Record and Snapshot write runs:

```bash
cd libs/sensor && uv run --frozen outpost-sensor serve --device <driver> --name <name> \
  --control-port <P> --ws-port <P> --recordings-port <P> \
  --installation ~/.config/outpost/installation.json
```

`--device` is a registered driver (`outpost-sensor drivers`), `--name` the sensor's channel name
(lower case, digits, hyphens), `--serial` picks one device when several are plugged in, and `--start`
names streams to start at once. The three ports are required (`0` takes a free one, printed). Then name
the reader under `readers` in the same installation file, with the ports it printed, and deploy (or
restart) the Workshop's view of it: `"readers": {"<name>": {"control": P, "ws": P, "recordings": P}}`.
`--installation` is how the reader finds `<data>/runs` (`layout.runs`): without it, the machine's own
installation file is tried when a run is asked for.

- **The reader needs write access to `<data>/runs`.** The Observatory mounts it read only; the reader,
  on the host, is the one writer, so the user that starts it must own or be able to write the folder.
- **The precondition.** An Observatory older than the heartbeat counts each `alive` record as a reject.
  So a machine's reader writes runs only once that machine's Observatory lists `alive` in
  `GET /api/v1/health`'s `record_kinds`: the Workshop refuses Record and Snapshot (the reader is not
  asked) with "the Observatory at URL is older than this Workshop ... deploy it first", or with a
  line saying none is named or it did not answer; and the smoke fails an Observatory without it when
  the Workshop is in the stack. Deploy first, start the reader after.
- **A slow first list.** The new index columns (`unit`, `serial`, `role`) are filled by re-reading
  every run once, at the first Observatory start after the deploy: about 2662 runs on the X3's index,
  so the first `GET /api/v1/runs` is slow once. Not measured; wait for it before judging the smoke.

## What it does not do

- It does not start the gate, the navigator, the simulator or a sensor reader; they run on the
  host (the reader: below).
- It does not make the profile store's first version (`runfile.profilestore.Store.seed`).
- It does not give Mission Control robot files of its own: the default is the commit's
  `robots.example` (the fake robot). A robot with `environments` entries in the installation has
  none: the deploy mounts the folder its host service keeps the gate's socket in (above), and
  Mission Control reads the rest from that service.
- The Observatory's `robots/` (descriptions, meshes) is the checkout's, because `make robots`
  makes the meshes there and git does not hold them: `--robots-dir`.

## Proof, on a test stack

Another project (`robotics-lab-test`), other ports (18070, 18060), folders under
`~/.cache/robotics-lab-tests`, a test installation file; the deployed stack was never touched.

```bash
make sim-deployed COMMIT=<sha> ROOT=<folder> PROJECT=robotics-lab-test VIEWER_PORT=18070 CONTROL_PORT=18060
```

It brings the duck up through a host service (`outpost-host serve` over the test's own
installation, which the container is handed), as `make sim-duck` does, deploys twice (the
second after a token exists), starts a point goal from the page at `/control/` of the
Observatory's address, and checks that the duck got there, that the run is in the Observatory,
what the container was given, and the smoke after it.
