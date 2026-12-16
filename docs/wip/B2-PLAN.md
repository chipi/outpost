# B2: the commands that survive (plan)

**Status:** plan, 2026-12-16, for [MACRO-PLAN](MACRO-PLAN.md) "Phase B2" and "Gate B2". Written on
branch `b2-commands` from origin/main `ea319fe2`. The names are
[ADR-0041](../adr/ADR-0041-one-ecosystem-one-naming.md) decisions 2, 4, 5, 6, 7, 11, 12 and
[TARGET-ARCHITECTURE](TARGET-ARCHITECTURE.md) section 4; nothing here invents a name, and each
place where the mapping is silent or the code as built contradicts it is in "Open names" (section 6),
left unchanged and not guessed. Recorded runs and history keep their strings (decision 10).

## 1. Choices made where the mapping gives a name but not a shape

| # | Choice | Why |
| --- | --- | --- |
| 1 | `outpost-runner` is one command with subcommands, a dispatcher over the existing modules (`outpost_runner.main`); each subcommand's own `main()` keeps its flags | the mapping says one command; the modules are tested as they are |
| 2 | `outpost-gate --robot R --env E` is one command and one flag surface (parsed once, in `outpost_gate.args`, stdlib), installed in each venv that holds a gate program: the NXT's venv (it serves `nxt-shooterbot` and, from `apps/ev3-gate` by path, `ev3-base`) and the runner's venv (the duck's gate proxy). The host picks the venv by the robot's `robot.json` | a dispatcher in one venv would import across venvs; `outpost_gate` has no dependencies and the brick's copy of its core must stay standard library |
| 3 | `robot.json`'s `backend` values (`nxt-web`, `ev3-gate`) stay: they are values naming a gate program, not commands | the mapping names no new value |
| 4 | The duck's operator tools become `observatory record`, `rerun`, `picture`, `world`, `replay`: the Observatory finds the robot's program by name in its registration (new optional key `tools`, same shape as `payload`) and runs it. No code moves and the Observatory's boundary stays `{runfile}` | `replay` imports the duck's ToF plugin and profile, `picture` the apartment layout, `record` the host library and the duck's body server, `to_rerun`/`world` need `rerun-sdk` (not in the Observatory's venv; no new dependency): none can move as code yet (section 6) |
| 5 | `duck-site` becomes `mission-control site …`, a client of Mission Control's own API (the site API already exists) | the mapping, through the API |
| 6 | `duck-model` becomes `outpost-runner model …` | the mapping; `LAYER` is the string `local_controller`, which the runner may not import from the duck |
| 7 | `host-check`, `host-setup` become `outpost-host check`, `setup` (modules of `outpost_host`, the scripts go); `sim-lock` is already `outpost-host lock` | the mapping |
| 8 | A Make target `<c>-<verb>` with a verb in `sync`, `up`, `down`, `run` becomes `<verb>-<c>` | decision 7, applied to the targets the table does not list (marked "derived" below) |
| 9 | Ports: no gate has a code default any more (`--bind` is required); the referee 8061, Mission Control 8060, the Observatory 8070, render 8071, the host service 8050 stay | "one default per role, never shared"; each robot's entry names its gate, referee and truth ports |

## 2. The rename table

Source column: ADR = ADR-0041 decision; TA = TARGET-ARCHITECTURE section 4 table; D = derived by the
rule named (a name the tables do not list; the coordinator may overrule).

### 2.1 Commands

| Old | New | From |
| --- | --- | --- |
| `lab-nav-server` | `outpost-runner referee` | TA |
| `lab-challenge`, `-explore`, `-go`, `-eval`, `-rooms`, `-scenarios` | `outpost-runner challenge`, `explore`, `go`, `eval`, `rooms`, `scenarios` | TA |
| `lab-score-sheet` | `outpost-runner score-sheet` | TA |
| `lab-measure-cpu`, `-range`, `-walk` | `outpost-runner measure cpu`, `measure range`, `measure walk` | TA |
| `lab-link` | `outpost-runner link` | TA |
| `lab-gate` | `outpost-gate --robot duck --env pollen` (runner venv) | TA |
| `nxt-web` | `outpost-gate --robot nxt-shooterbot --env mujoco` (NXT venv); its page is `--page HOST:PORT` | TA |
| `ev3_sim.py` (workstation) | `outpost-gate --robot ev3-base --env mujoco` (NXT venv, loads `ev3_sim.py` by path) | TA |
| `ev3_gate.py` on the brick | unchanged | TA |
| `lego-connect` | `outpost-connect --robot R` | TA |
| `outpost-host serve, up, down, status, environments, place, lock` | unchanged (C3) | ADR 4 |
| `scripts/host-check`, `scripts/host-setup` | `outpost-host check`, `outpost-host setup` | TA |
| `duck-to-rerun`, `duck-record` | `observatory rerun`, `observatory record` | TA, shape 4 |
| `duck-pic`, `duck-world`, `duck-replay` | `observatory picture`, `world`, `replay` | TA, shape 4 |
| `duck-site` | `mission-control site …` | TA |
| `duck-model` | `outpost-runner model …` | TA |
| `duck-payload` (an unused script; the payload runs as `-m duck.payload`) | removed, no new name | silent, section 6 |
| `mission-control`, `observatory` | unchanged | TA |

### 2.2 Make targets (`ROBOT=` and `ENV=` as in `test-core-path` today)

| Old | New | From |
| --- | --- | --- |
| `nxt-sync`, `duck-sync` | `sync-gate`, `sync-robots` | TA |
| `control-sync`, `observatory-sync`, `libs-sync`, `mujoco-sync` | `sync-mission-control`, `sync-observatory`, `sync-libs`, `sync-mujoco` | TA; D 8 |
| `nxt-web`, `nxt-web-fake` | `run-gate ROBOT=…`, `run-gate FAKE=1` | TA |
| `test-unit`, `test-ev3`, `test-ev3-mutants` | `test-gate` (`ROBOT=nxt-shooterbot`, `ROBOT=ev3-base`), `test-gate-mutants` | TA |
| `test-duck`, `test-lego` | `test-robot ROBOT=…` | TA |
| `test-nxt-page`, `nxt-image-run` | `test-gate-pages`, `run-gate-image` | TA |
| `nxt-programs`, `nxt-image`, `screenshots-nxt` | `build-brick-programs ROBOT=…`, `build-gate-image`, `screenshots-gate` | TA |
| `test-lego-connector`, `test-simhost-nxt` | `test-connect`, `test-host` | TA |
| `sim-duck`, `sim-nxt`, `sim-ev3`, `sim-savemap` | `test-core-path ROBOT=…` (the robot's scenario suite runs after the core path; `SUITE=savemap` for the duck's S6) | TA, section 6 |
| `duck-model-fetch`, `duck-model-sha`, `duck-mujoco-version` | `fetch-simulator ENV=pollen`, `show-simulator ENV=pollen` | TA |
| `robots-duck`, `robots-lego` | `build-robot ROBOT=…` (`ROBOT=duck`; `ROBOT=lego` builds the four LEGO robots) | TA, section 6 |
| `control-up`, `control-down`, `control-run` | `up-mission-control`, `down-mission-control`, `run-mission-control` | TA; D 8 |
| `test-control`, `test-control-page`, `test-control-image` | `test-mission-control`, `test-mission-control-pages`, `test-mission-control-image` | TA; D (`test-<c>-pages`, `-image`) |
| `viewers`, `viewers-down`, `render-up` | `up-viewers`, `down-viewers`, `run-render` | TA; D 8 |
| `observatory-up`, `observatory-down` | `up-observatory`, `down-observatory` | D 8 |
| `viewer-up`, `viewer-down`, `test-viewer` | retired | ADR 12 |
| `sim-gate-scenarios`, `sim-core-goals`, `sim-deployed`, `test-runner-sim`, `test-floor-plan-sim`, `test-libs`, `test-mujoco`, `test-web`, `test-integration`, `test-contacts`, `test-touches`, `robots`, `rerun-export`, `video`, `ldraw-*`, `deploy*`, `stack-*`, `docs-*`, `ci*` | unchanged: no robot, no "lab", mapping silent | section 6 |

### 2.3 Make variables

| Old | New | From |
| --- | --- | --- |
| `NXT_DIR`, `NXT_PY`, `NXT_APP_DIR`, `EV3_DIR` | `GATE_DIR`, `GATE_PY`, `GATE_APP_DIR`, `GATE_BRICK_DIR` | TA; D (`GATE_APP_DIR`, `GATE_BRICK_DIR`) |
| `NXT_HOST`+`NXT_PORT`, `NXT_GATE_PORT`, `NXT_LINK`, `NXT_IMAGE`, `NXT_DATA` | `GATE_PAGE` (`127.0.0.1:8000`), `GATE_BIND` (`127.0.0.1:8001`), `GATE_LINK`, `GATE_IMAGE` (`outpost/gate:dev`), `GATE_DATA` | ADR 5, 7; D |
| `DUCK_DIR`, `DUCK_TESTS` | `ROBOT_DIR` (`robots/$(ROBOT)`), per-robot test lists keyed by `ROBOT` | TA |
| `DUCK_RL_URL`, `DUCK_RL_SHA`, `DUCK_RL_DIR`, `DUCK_MJCF`, `DUCK_VENV` | `SIMULATOR_URL`, `SIMULATOR_SHA`, `SIMULATOR_DIR`, `SIMULATOR_MJCF`, `SIMULATOR_VENV` | TA; D |
| `CONTROL_*`, `MC_*` in the Makefile and compose | `MISSION_CONTROL_*` | ADR 6 |

### 2.4 Environment variables, entry-point group, tags

| Old | New | From |
| --- | --- | --- |
| `MC_*` (`MC_ROBOTS`, `MC_STATE`, `MC_HOST`, `MC_PORT`, `MC_REQUIRE_TOKENS`, `MC_MCP_ALLOW_REAL`, `MC_MCP_CLIENT`, `MC_TOKEN`, `MC_URL`, `MC_SHOTS`, `MC_ONLY`, `MC_ROBOT_FOLDER`; compose: `MC_PORT`, `MC_BIND`, `MC_ROBOTS_DIR`, `MC_STATE_DIR`, `MC_UID`, `MC_GID`, `MC_MEM`, `MC_IMAGE_TAG`) | `MISSION_CONTROL_*` with the same suffix | ADR 6 |
| `NXT_LAB_DATA` | `OUTPOST_GATE_DATA` | TA: `--data` is the Observatory folder in the same program, so the gate's own folder is a variable |
| `NXT_DATA_OWNER` | `OUTPOST_DATA_OWNER` | ADR 6 (machine-wide) |
| `OUTPOST_SITES` | `OUTPOST_SITES` | ADR 6 |
| `NXT_WEB`, `NXT_PY`, `LEGO_CONNECT` (test plumbing: the program's path) | `OUTPOST_GATE`, `OUTPOST_GATE_PY`, `OUTPOST_CONNECT` | ADR 6; D |
| group `robotics_lab.robots` | `outpost.robots` | ADR 2 |
| image tag `nxt-lab-nbc` | `outpost/nbc` | ADR 2 |
| image `robotics-lab/nxt-web` | `outpost/gate` | D |

Kept, not ours: `DUCK_SIM_ROBOTD_EXTRA`, `duck-sim`, `duck-ether` (Pollen's program and its variable),
`OUTPOST_SIM_LOCK*` (decision 11's exemption), `OUTPOST_POLLEN_DIR`.

### 2.5 Flags (only the ones the decision-5 table lists)

| Old | New | Where |
| --- | --- | --- |
| `--host` + `--port`, `--listen` | `--bind HOST:PORT` (a Unix socket path where it took one) | the gates, the connector's socket, the referee, the duck's gate proxy, Mission Control, the Observatory and its render service, the navigators' servers |
| `--miniview-data` | `--data` | the runner, the gates, the duck's tools |
| `--sim`, `--sim-mujoco` | `--env` | the NXT gate (`--sim` is `--env mujoco`), the EV3's workstation program |
| `--dir`, `--state` for output | `--out` | `link` (`--dir`), the render service (`--state`) |
| `--robot-socket`, `--upstream`, `--socket` (a gate's) | `--gate` | the referee, `go`, the duck's gate proxy, the duck's recorder |
| `--client-name` | `--client` | the duck's gate proxy |
| `--gate-host` + `--gate-port` | `--bind` (the NXT's gate socket); the page is `--page HOST:PORT` | the NXT gate |
| (new) `--robot R` | the connector resolves its profile from the registry | `outpost-connect` |

Mission Control's `--state` (its store, not an output), `link --host` (an ssh address, the only
meaning `--host` keeps once the host file and the bind address are gone), `--takeover`,
`--takeover-names`, `--depth-socket`, `measure_range --socket` and `measure_score --sim` are not
changed (section 6).

## 3. The generic run tools (consolidation 8), tool by tool

| Tool | Command | How, now | Moves as code when |
| --- | --- | --- | --- |
| `to_rerun` | `observatory rerun` | runs the robot's registered `tools.rerun` | `rerun-sdk` is a dependency of the Observatory |
| `record` | `observatory record` | `tools.record` | the Observatory may import the host library, or the recorder reads through the gate (open, 6) |
| `replay` | `observatory replay` | `tools.replay` | the ToF plugin loads by robot name (item 8) |
| `miniview` | `observatory picture` | `tools.picture` | the apartment layout comes from the run's scene (item 8) |
| `world` | `observatory world` | `tools.world` | same, and `rerun-sdk` |
| `site_cli` | `mission-control site …` | MC API client; the site logic stays behind the API | done in B2 |
| `model_cli` | `outpost-runner model …` | the code moves (stdlib only) | done in B2 |

The Observatory's boundary is not widened. `runfile.registry` gains the optional `tools` key
(program lists like `payload`; a robot without it answers "no such tool for this robot").

## 4. What each rename touches

| Component | Files |
| --- | --- |
| runner | `libs/runner/pyproject.toml` (scripts), `outpost_runner/main.py` (new), `navapi.py`, `gate.py`, `link.py`, `go.py`, `challenge.py`, `cli.py`; `CONTRACT.md`; tests (`test_lego_commands`, `test_gate_proxy`, `test_link`, `test_navapi_*`); the host's `drivers.py` and `service.py` (`REFEREE_PROGRAM`) which start the referee by name |
| host | `libs/simhost/src/outpost_host/{drivers,host,mujoco,kinds,simulator,service,cli}.py`, new `check.py`, `setup.py` (from `scripts/host-check`, `host-setup`), their tests, `libs/simhost/README.md`, `scripts/nightly/outpost-host.service` |
| gate programs, connector | `robots/nxt-shooterbot` (pyproject, `outpost_brick/web.py`, tests), `libs/gateserver` (`args.py`), `apps/ev3-gate/ev3_sim.py`, `apps/nxt-web/{Dockerfile,README.md,scripts}`, `libs/legoconnect` (pyproject, `cli.py`), `robots/*/robot.json` (`ports`/`backend` comments only), the host's spawn of both, `libs/navcore/tests/test_*_sim.py`, `libs/legoconnect/tests`, `libs/simhost/tests`, `apps/mission-control/tests` (stack plumbing: `corepath.py`, `standin.py`) |
| duck, registrations | `robots/duck/pyproject.toml` (scripts removed), `registration.json` (`tools`), `libs/runfile/src/runfile/registry.py` and its test, `apps/observatory/src/observatory/cli.py` (the five verbs), `apps/mission-control/src/mission_control/cli.py` (`site`), `duck/model_cli.py` to the runner, docstrings |
| Make, CI | `Makefile`, `.github/workflows/ci.yml` (job targets, cache keys), `scripts/test_makefile_robots.py`, `scripts/deploy.py` and `scripts/test_deploy.py` (images, `MC_*`), `compose.yml` and `apps/*/compose.yml`, `apps/*/Dockerfile`, `scripts/nightly/nightly-sim.sh` and `outpost-nightly.service` (`sim-duck`), `scripts/viewers.sh`, `scripts/nxt_shots.py`, `scripts/look_shots.py` |
| env, flags, ports | `apps/mission-control/src/mission_control/cli.py` and tests (`MC_*`), `libs/runfile/src/runfile/{installation,registry}.py`, `robots/duck/src/duck/robot.py` (`OUTPOST_SITES`), `robots/nxt-shooterbot/.../recorder.py` (`NXT_DATA_OWNER`) |
| docs | `docs/guides/command-line.md`, `AGENTS.md`, `README.md`, the `CONTRACT.md` files (runner, Mission Control, Observatory), `.claude/skills/*` (`sim-run`, `challenge-batch`, `robotics-run-read`), `docs/guides/nightly-duck.md`, `docs/surfaces.md` (current, not history) |
| guard | `scripts/check_names.py`: the B2 entries of `ALLOW` removed (`NXT_LAB_DATA`, `nxt-lab-nbc`, `robotics_lab.robots`, the runner, duck and nxt-web commands, every robot-named target and variable); only the two non-B2 notes stay (`ROBOTICS_LAB_HOST` in `libs/simhost/README.md`, `MINIVIEW_*` in `apps/observatory/tests/test_env.py`); `scripts/test_check_names.py` follows |

History (`docs/history`, dated `docs/wip`, ADRs and RFCs) is not rewritten (decision 10).

## 5. Retirements still open from decision 12

| Item | State on origin/main | In B2 |
| --- | --- | --- |
| `nav2/`, `robots/lego` | gone | none |
| `duck-*` deprecated aliases | the eight `duck-*` scripts are the aliases' last form | gone with section 2.1 |
| `miniview` command, `MINIVIEW_*` | gone; two retired-variable tests stay | none |
| `viewer-*` Make aliases | `viewer-up`, `viewer-down`, `test-viewer` | removed |

## 6. Open names and contradictions (not guessed)

1. **`record` is not generic.** TA says `record` reads only the run file; it opens robotd's
   socket and the body server through `outpost_host` and writes `/duck/*` topics. It cannot move
   into the Observatory (boundary `{runfile}`): `observatory record` launches the robot's tool
   (shape 4). Decision needed: keep that, or a recorder through the gate.
2. **`replay`, `picture`, `world`, `rerun`**: commands named by the mapping, code stays the duck's
   until item 8's conditions hold; same decision as 1 for the registration key's name (`tools`).
3. **`duck-payload`**: no mapping; unused as a command; removed.
4. **`--takeover`, `--takeover-names`**: TA lists `--takeover` under `--client`, but a list of
   clients that may take the lease is not one client's name (and `--client` is the navigators' own
   name); unchanged.
5. **`--depth-socket`** (connector), **`measure_range --socket`** (a depth socket, not a gate),
   **`measure_score --sim`** (run folders, not an environment): no name in the table; unchanged.
6. **Gate ports with no default** (required `--bind`): the tables name no per-robot default.
7. **`robot.json` `backend` values** `nxt-web`, `ev3-gate` stay (shape 3); a new value needs a name.
8. **`sim-*` scenario suites** (`sim_duck.py`, `sim_nxt.py`, `sim_ev3.py`, `sim_savemap.py`) are
   not core-path stages; folding them into `test-core-path` (shape in 2.2) makes the duck's target
   about 25 minutes; the selector `SUITE=` is mine.
9. **`robots-lego`/`robots-duck` to `build-robot ROBOT=`**: `ROBOT=lego` is a group, not a robot;
   the LEGO targets build four robots from one LDraw library.
10. **Silent targets kept**: the list at the end of 2.2.
11. **The EV3's brick file** stays in `apps/ev3-gate` (TA: it moves to `robots/ev3-base/`); a
    move of files, not a name; `GATE_BRICK_DIR` names the folder meanwhile.

## 7. Switch-over on the live machine (the coordinator's; not done here)

In order, after the branch is merged to main and the operator has no run in progress:

1. `outpost-host status` and `curl -s http://127.0.0.1:8050/status`: every robot down, no lock held.
2. In `/work/robotics-lab/main`: `git pull`, then `make sync-gate sync-libs sync-mission-control
   sync-observatory sync-robots sync-mujoco` (the renamed commands appear, the old scripts leave
   each venv).
3. `systemctl --user restart outpost-host.service` (its unit is unchanged: `outpost-host serve`);
   it starts `outpost-runner referee` and `outpost-gate` by their new names.
4. The environment: rename `MC_*` to `MISSION_CONTROL_*` wherever the deployed Mission Control's
   environment is set (the deploy overlay and any unit), `DUCK_SITES` to `OUTPOST_SITES`,
   `NXT_LAB_DATA` to `OUTPOST_GATE_DATA`, the compose variable `MC_BIND` (the published interface)
   to `MISSION_CONTROL_PUBLISH`,
   `NXT_DATA_OWNER` to `OUTPOST_DATA_OWNER`; no change in `~/.config/outpost/installation.json`
   (it names registrations, not commands).
5. Redeploy the stack with a rollback ready: `make deploy-dry COMMIT=<sha>`, `make deploy
   COMMIT=<sha>`, `make deploy-smoke`; `make deploy-rollback` if it fails.
6. The nightly unit: `scripts/nightly/outpost-nightly.service` and `nightly-sim.sh` run the new
   target names; `systemctl --user daemon-reload` if the unit file is copied, then
   `systemctl --user start outpost-nightly.service` once, by hand, under the lock.
7. Smoke by hand: `make test-core-path ROBOT=nxt-shooterbot ENV=mujoco`.
8. Anything that calls the old names (shell aliases, the operator's notes) is the operator's.

## 8. What was built differently from sections 1 to 6

Found while building; the plan above is the intent, this is the record.

- `NXT_LAB_DATA` became `OUTPOST_GATE_DATA`, not a flag (`--data` is the Observatory's folder in
  the same program).
- `outpost-gate` has `--page HOST:PORT`, optional: without it the NXT's gate has a socket and no
  page. `--env` is `mujoco` or `real`; Pollen's gate proxy takes `--env pollen`.
- `observatory serve` and `render-serve` take `--bind`; `render-serve --state` is `--out`;
  `outpost-runner link --dir` is `--out`. `mission-control serve --bind` replaces `--host` and
  `--port`; its container variable is `MISSION_CONTROL_BIND`, and the compose file's published
  interface is `MISSION_CONTROL_PUBLISH`.
- `test-core-path` takes the robot's scenario suite after the core path (`sim_nxt.py`,
  `sim_ev3.py`, `sim_duck.py`; `SUITE=savemap` the duck's S6), so the nightly runs one target.
  `sim-core-goals` stays a target of its own.
- `show-simulator ENV=pollen` prints two lines (`model <sha>` and `mujoco <version>`); the CI
  cache keys read them.
- `build-robot ROBOT=lego` builds the four LEGO robots; `ROBOT=<name>` builds one.
- The Make variables `ROBOT` and `ENV` default to `nxt-shooterbot` and `mujoco`.
- `mission-control site` is an API client of a running Mission Control, so `duck-site`'s file
  access is gone; `sim-areas` keeps its frames arithmetic (`site_cli.room_outlines`).
