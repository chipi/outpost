# RFC-0053 step c9: the capped live run, prepared and proved at no cost

> **Since 2026-12-29** there is no `max_calls_per_goal` (RFC-0053 3.9.3 as amended): a goal's time and
> its money end its calls. Where this page names that number or `--cap-demo`, it says how the runs of
> that date were made; `--usd` is the limit now.

**Date:** 2026-12-26. **Status:** two live goals were run on 2026-12-26, 5 paid calls in all, under
the operator's go of that day (cap 50); section 7 has the result. Sections 2, 3 and 6's frame checks
were run with the gateway library's fake provider on loopback, at no cost.

The order (the operator, step c9 of
[RFC-0053](../rfc/RFC-0053-the-model-gateway-runner-and-host-side.md)): one goal on `ev3-base-oak` in
`scenes/apartment-objects`, the gateway's vision model on rendered frames, at most 50 calls,
labelled `build.remote: live`, the result a report and not a record.

## 1. What changed to make it possible

| Change | Where |
| --- | --- |
| One gateway configuration. The host service reads the installation's `gateway` block (the Workshop's, [RFC-0055](../rfc/RFC-0055-the-workshops-model-tools.md) section 1) and gives the perception process `--gateway-base`, `--model` (the block's first alias) and `--coords` (that alias's convention) as arguments and `key_file` as `OUTPOST_MODELGATE_KEY_FILE_VISION`, a path. The service's own variable is no longer read. No `gateway` block is a failed `perception` row. The private model table is deleted. | `libs/simhost/src/outpost_host/perception.py`, `apps/perception/src/outpost_perception/gatewayconf.py`, `cli.py` |
| A placement no longer removes the image face's socket. `mujoco.stop`, which every `runner.place` runs, unlinked it, and the face (a process of its own, kept running) was left with a socket nobody could reach: the perception process answered `no_frame` for the whole goal. Found by this run; the repro is in `libs/simhost/tests/test_image_face.py`. | `libs/simhost/src/outpost_host/mujoco.py` |
| `ev3-base-oak`'s library profile has the perception block (`variants.sim.sensors.perception`: segment `vision.point`, period 3 s, `max_calls_per_goal` 50, a `cube` vocabulary; every number `chosen`, `measured` and `why` name the c9 run). It had none (RFC-0053 c4 was not on main), so the host service started no perception process. The operator's go of 2026-12-26; `test_kit_variants` allows that one difference in `variants`. The run uses the registered profile, through `registry.profile_file`. | `robots/ev3-base-oak/profile.json`, `libs/runfile/tests/test_kit_variants.py` |
| The referee writes `build.remote: "live"` into the official run's build record (and `runner.json`'s) when a call of the perception process's recording reached a model; the build id is unchanged (ADR-0028's amendment: a label, never a name). The run record is written at the goal's start, so `mcapio.compact` takes `amend_run`, fields that replace the run record's own as the file is compacted. | `libs/runner/src/outpost_runner/navapi.py`, `perceptioncheck.remote_of`, `libs/runfile/src/runfile/mcapio.py`, `truthcopy.py` |
| The live script refuses a tree with an uncommitted change to a tracked file (the build id would say `-dirty`) and a registered cap over 50. | `scripts/slow_loop_c9.sh` |
| The two RFCs say it: RFC-0053 3.3 and RFC-0055 section 8 each had the perception process on the service's own environment variable. | `docs/rfc/` |

RFC-0053 3.3 and RFC-0055 section 8 did not conflict with each other (both put the path in the
service's environment for the perception process); the change is the operator's order of
2026-12-26 and both now say so.

## 2. What the zero-cost run showed

Run 2026-12-26 under `outpost-host lock` (it waited for the lab's lock, held by another job, and
took it when it was free), on a scratch installation and a scratch `outpost-host serve`,
`scripts/slow_loop_c9.sh fake <dir> <port> 3` (the `3` is `--cap-demo`). Runs: the one that found
the socket, then cap 3 and cap 50 after the fix, then the committed tree's (cap 3, in the table).

| Item | Evidence |
| --- | --- |
| The image face answers `camera.image` | the perception process got frames: `results {"answer": 3}` and the fake provider received 3 requests; before the fix, `outpost-perception: no frame: ... [Errno 2] No such file or directory` three times |
| Perception made calls and the official run holds the `answers` part | `official run: .../run.mcap parts [{"program": "outpost-perception", ... "streams": ["answers", "calls"]}] sensor records {"/perception/calls": 3, "/perception/answers": 4}` |
| `perception_check` against the four cubes | `{"state": "checked", "by": "truth", "answers": 4, "answers_placed": 3, "detections": 12, "matched": 12, "scene_objects": 4, "remote": "live", ...}`. The fake provider points at the same four pixels each time, so `match_error_m` (median 2.84 m, max 4.99 m) says nothing about a model |
| `truth_connections` 0 for the navigator | `truth_connections: {"checks": 5, "max": 0}` |
| `perception_connections` as designed | `perception_connections: {"checks": 5, "max": 0}`: the second count, the perception process's own connections to the truth, is 0 |
| The cap | profile `max_calls_per_goal` 3: `results {"answer": 3, "unavailable:goal_cap": 1}`; with 50 the goal ended first, 4 calls, no `goal_cap` |
| The goal | `goal.status: reached`; the robot placed at `(0, 2.3, 1.5708)` first, `truth_pose [0.0, 2.2987, 1.5708]` |
| Taken down | `ev3-base-oak: down`; the scratch service and the fake provider were stopped by pid; no process of the run was left |

## 3. What the run showed that the order did not say

1. **The cap is the profile's number only.** RFC-0053 3.9.3 recommends the goal's own time over
   `period_s`; the referee does not send `max_s` (`libs/runner/src/outpost_runner/navapi.py`,
   `PartRecording(self.perception["control"])`), so `max_calls_per_goal` (50) is the cap.
   `--cap-demo N` of the zero-cost run derives a scratch store from the registered profile with
   that one number changed, to see `goal_cap` in a short goal. It is for the zero-cost run only:
   `slow_loop_c9.sh live` takes no cap argument.
2. **The near goal is short.** The default goal, 1 m from the start, was reached in about 12 s: 3 to
   4 calls, not 50. A farther goal (not tried) would take more.
3. **The `cube` vocabulary.** The scene's four objects are all `kind: cube` and differ by label and
   colour, and the check pairs a detection with an object of its own kind, so the profile has one
   kind, `cube`, with the four colours as aliases.
   Changed after both goals (RFC-0058 D3): one kind per colour, `red_cube` and so on, in the scene
   and the profile, and plain `cube` is dropped.

## 4. The live run's command (run 2026-12-26, section 7)

The operator's gateway configuration, as far as this machine shows it: the operator's installation
(`~/.config/outpost/installation.json`) has **no `gateway` block** and no `ev3-base-oak` entry. The
vision key file is `~/robotics-lab/vision-litellm.env` (mode 0600, the B2 experiment's
`--env-file`, holding `LITELLM_API_KEY` and `LITELLM_API_BASE`). It was not opened for its key and
its content is not printed here. The commands below build a scratch installation whose `gateway`
block takes `base_url` from that file's `LITELLM_API_BASE` and names that file as `key_file`; the
Workshop's own block, if the operator has one elsewhere, is the same shape. The scratch installation
never replaces the operator's.

```bash
cd /work/robotics-lab/main      # the checkout this branch is merged into; apps/perception, libs/simhost
                                # and apps/observatory synced (make sync-perception sync-libs sync-gate),
                                # robots/ev3-base/meshes built (make ldraw-fetch build-robot ROBOT=ev3-base)
libs/simhost/.venv/bin/outpost-host lock -- scripts/slow_loop_c9.sh live ~/.cache/rls/c9/live 18954 ~/robotics-lab/vision-litellm.env
```

It refuses to start on a tree with an uncommitted change to a tracked file: run it from the
checkout after this branch is merged and committed, so the build id has no `-dirty`. What it does,
in order: `prepare` (scratch installation with the gateway block and the registered profile);
`outpost-host serve --bind 127.0.0.1:18954` (its pid kept); `outpost-host up ev3-base-oak mujoco
--scene apartment-objects`; `runner.place` at `(0, 2.3, 1.5708)`; one `goal.start` to the referee
(point `(1.0, 2.3)`, `map_mode: scene`); the evidence lines; `down`; the service stopped by its
pid. The paid calls are the perception process's, at most 50 (the profile's cap of 50, then
`goal_cap`), 3 s apart, one in flight at a time; the key's own budget (RFC-0052 section 5) is the
second limit.

Read afterwards, in the scratch folder `~/.cache/rls/c9/live`:

- `state/host/ev3-base-oak-mujoco/nav/<run>/runner.json`: `perception_check`, `truth_connections`,
  `perception_connections`;
- `data/runs/ev3-base-oak/apartment-objects/<run>/run.mcap`: the `answers` and `calls` parts
  (`cost_usd` of each call is in the `calls` records);
- `state/host/ev3-base-oak-mujoco/outpost-perception-ev3-base-oak.log`: the process's own lines.

The report says: this was one goal on a simulator, `build.remote: live` (the referee wrote it), a
clean depth (RFC-0053 Q44, so the numbers are optimistic), and the check's numbers are read, not
compared as arms (3.8.6). It is not a record and is not kept as one.

## 5. Not covered

- No paid call, no real model: what a real ER 2 answers, its latency and cost, `over_budget`,
  `timeout` and `parse_failure` on the real wire are not exercised here (the library's own tests have
  them on the fake).
- The key file's mode check, the base's https check and a real LiteLLM route are exercised by the
  live run only; `prepare` read the base from the real key file once, to write the scratch
  installation, and made no request.
- The fake provider's answers are fixed pixels: the check's pairing and errors are not a measurement.
- A goal long enough to reach 50 calls and `goal_cap` at 50 was not run; the cap was shown at 3.
- The Docker deployment, a real robot and Mission Control were not involved.

## 6. The second live goal: the cubes in view (run 2026-12-26, section 7)

The first live goal (start `(0, 2.3, +pi/2)`, goal `(1.0, 2.3)`) made 3 calls and the model answered
`[]` each time, rightly: from that start every cube was behind the robot or outside the 69 degree
field. The zero-cost rehearsal's 12 of 12 matches hid it, because the fake provider points at fixed
pixels.

The new case: start `(0, 2.3, -pi/2)`, facing the red cube `(-0.3, 1.5)` (0.78 m, about 20 degrees
to one side) and, far ahead, the green one `(0.1, 0.0)`; goal `(0.1, 0.9)`. The goal `(0.5, 1.0)`
first proposed is inside the wall `wC_m2` of the scene, and the referee refused it
(`no path on the map`). The track of the zero-cost run came no nearer than 0.32 m to the red cube
and 1.08 m to the green one: no contact.

The start and the goal are arguments (`--start X,Y,YAW`, `--goal X,Y`) of `slow_loop_c9.sh` and of
`slow_loop_c9.py goal`; the defaults are unchanged. `--keep-frames` keeps every frame sent to the
model in `<DIR>/state/host/ev3-base-oak-mujoco/perception/frames/<image_sha256>.png`, the hash the
call record carries. It is a diagnostic of `outpost-host serve` (it gives the process
`--keep-frames`), not a robot value. `scripts/slow_loop_c9_frames.py DIR` checks each kept frame:
size and encoding against the profile's camera block, the colour order (the red cube must read
red), and, from the truth track at the capture instant, which scene objects are in the field and
whether their colour is at the projected pixel.

What the two frames of the zero-cost run show (`337d4dcb...c7a5.png` at the start,
`f7bcedd9...18ff.png` in the corridor): 640x480 PNG, as the profile says; not black and not stale
(the second differs from the first, and the first has the same hash in two separate runs at the
same pose); the red cube reads red (RGB 23, 1, 1) at pixel (514, 179), right of centre, 0.78 m
away; the green cube at (299, 136) at the start (2.2 m) and at the centre, large, at 1.26 m in the
second; the blue one is a few pixels. The scene is dim: a cube's pixels are below 50 of 255.
**The image has nine yellow vertical lines (about 7,400 pure-yellow pixels), the gate's drawn
rays or similar, which a model may take for the yellow cube.** That is the computer vision
session's to look at.

```bash
cd /work/robotics-lab/main
libs/simhost/.venv/bin/outpost-host lock -- scripts/slow_loop_c9.sh live ~/.cache/rls/c9/live2 18954 ~/robotics-lab/vision-litellm.env --keep-frames --start 0,2.3,-1.5708 --goal 0.1,0.9
apps/perception/.venv/bin/python scripts/slow_loop_c9_frames.py ~/.cache/rls/c9/live2
```

The second command reads the kept frames and the truth at no cost. The cap is still the registered
profile's 50; this goal is short (about 6 s, 2 calls in the rehearsal).

## 7. What the two live goals showed (a report, not a record)

Both goals were one goal each on a simulator, `ev3-base-oak` in MuJoCo in `scenes/apartment-objects`,
the model `robot-er2` through the gateway, the key file `~/robotics-lab/vision-litellm.env` (not
opened here), from a clean committed tree. The scratch folders are `~/.cache/rls/c9/live` and
`~/.cache/rls/c9/live2`; nothing of either is kept as a record.

| | First goal | Second goal |
| --- | --- | --- |
| Commit, build | `brain@1c2a7c568457`, `"dirty": false`, `"remote": "live"` | `brain@348f93b364fb`, `"dirty": false`, `"remote": "live"` |
| Start, goal | `(0, 2.3, +pi/2)` to `(1.0, 2.3)` | `(0, 2.3, -pi/2)` to `(0.1, 0.9)`, frames kept |
| Goal | `reached`, `EXIT=0` | `reached`, `EXIT=0` |
| Calls | 3, all `answer`, 1.6 to 1.8 s, 1,188 tokens in and 58 to 106 out each | 2: one `answer` (3.2 s, 1,188 in, 544 out) and one `no_answer`, reason `goal_ended` (in flight when the goal's recording stopped) |
| What the model said | `[]` three times | four `cube` points in the first frame |
| Truth | `truth_connections` and `perception_connections` max 0 | the same |
| `perception_check` | `answers_placed 3`, `detections 0` | `answers_unplaced 1`, nothing judged (below) |

**The first goal saw nothing, rightly.** From its start every cube was behind the robot or outside
the 69 degree field (section 6). Its frames were not kept, so what the camera showed is inferred
from the poses, not seen.

**The second goal's one answer, judged by hand.** The frame (`193485b6...edb1e.png`, the same hash as
the zero-cost frame at that pose, with the computer vision session's camera fix d9719f82: no
rangefinder rays drawn, a lit room) shows the red cube near, the green and blue far, and a grey box
of furniture. The model's four points, and each one placed in the world with the robot at its
placed pose `(0, 2.3013, -pi/2)`:

| Pixel | What is there in the frame | Range given | Placed at | Nearest cube, distance |
| --- | --- | --- | --- | --- |
| (515, 187) | the red cube | 0.76 m (truth 0.78) | (-0.27, 1.59) | red, 0.09 m |
| (299, 148) | the green cube | 2.25 m (truth 2.22) | (0.10, 0.05) | green, 0.05 m |
| (331, 137) | the blue cube | 2.21 m (truth 4.22) | (-0.05, 0.10) | green, 0.18 m: blue placed 2 m short |
| (387, 151) | the grey box, not a scene object | 2.19 m | (-0.29, 0.14) | green, 0.42 m |

In the image the model found all three cubes in view and called the grey box a cube too: it is
box-shaped, and the vocabulary asks for `cube` only. In the world, two of four detections land
within 0.1 m of their cube.

**Three findings for the build.**

1. **The check judged nothing because the first frame came before the truth log.** The frame was
   captured 107 ms before the truth log's first sample; `truthcopy.MAX_GAP_NS` is 100 ms, so the
   answer is `unplaced` and none of its detections is judged. The robot was standing at its placed
   pose. The truth log should start before the perception process's first capture, or the check
   should take the placement's pose for a frame before the first sample.
2. **The ranging was the ground plane, not depth.** Every detection says `ranged_by:
   ground_plane` (`apps/perception/src/outpost_perception/convert.py`: depth is used only when a
   depth image comes with the frame). Near the horizon a pixel's ground-plane range swings by
   metres, which is the blue cube's 2 m. The image face renders depth too; why the perception
   process had none is not checked.
3. **A short goal gives one answer.** The goal took about 5 s, with a 3 s period: one answer, and
   the second call was cut by `goal_ended`. A longer goal past the cubes gives more answers to judge.

Not covered: one answer is not a measurement of the model; no threshold is set (RFC-0053 Q43);
depth is clean in the simulator (Q44); the cost in dollars is not in the call records read here,
only tokens; the first goal's frames were not kept.

## 7a. After the two goals: the three findings worked (2026-12-26, no paid call)

All of this ran on the gateway library's fake provider, under `outpost-host lock`, in scratch
folders under `~/.cache/rls/slowloop-next/`.

1. **Finding 1 is fixed.** The referee reads the truth of the standing robot twice, once before the
   perception recording starts and once after it (`NavRunner._stood`,
   `libs/runner/src/outpost_runner/navapi.py`), and those two reads are the truth log's first
   samples. The truth stays with the referee (ADR-0022): the navigator and the perception process
   are given nothing, and the check judges as before. It is the first of the two options because
   the second (the placement's pose for an early frame) would make the check trust a pose the log
   never held. The test is in `libs/runner/tests/test_perception_hand_off.py` ("the first answer,
   captured before the sampler's first sample ... is placed by the pose the robot stood at and
   judged against the scene's object"): red before the change (`answers_placed 0, answers_unplaced
   1`), green after. In the zero-cost run with the c9 start and goal, the first frame's nearest
   truth sample is 2 ms from its capture and both answers are placed (`answers_placed 2`).
2. **Finding 2 was wrong: the detections were not all ranged by the ground plane.** The live
   recording (`~/.cache/rls/c9/live2/.../20261226T132153-953-perception.mcap`) says `ranged_by:
   depth` for the green cube's point (299, 148, range 2.25 m) and for the grey box's (387, 151,
   2.19 m), and `ground_plane` for the red cube's (515, 187) and the blue one's (331, 137).
   `--keep-frames` now keeps each frame's depth beside it (`<image_sha256>.depth.png`, 16-bit
   millimetres) and `scripts/slow_loop_c9_frames.py` reports the depth at each cube's projected
   pixel and at each model point. The frame of the live goal has the same hash in the zero-cost run
   (`193485b6...edb1e`), and its depth reads: green at (299, 148) 2130 mm, 25 of 25 pixels of the
   5x5 window non-zero; at the projected centre (299, 136) 2118 mm, 15 of 25; the grey box 2054 mm;
   red at (515, 187) 0 mm and blue at (331, 137) 0 mm, both outside the face's 0.8 to 4.0 m band by
   design (0.78 m and 4.22 m). So the blue cube was placed 2 m short for the reason the band gives,
   not for a missing depth, and `convert.depth_at` (the median of the non-zero pixels of a 5x5
   window) already does what a one-pixel miss would need. No fault of the image face was found.
3. **Finding 3: a longer goal.** Start `(0, 2.3, -pi/2)`, goal `(0.2, -0.4)`; `(0.3, -0.4)` was
   refused (`no path on the map`: it is 0.14 m from the wall `wC_m1`). The robot passes the red
   cube at 0.32 m and the green at 0.30 m, and sees the blue and the yellow. `goal.status:
   reached`, 6 answers, all 6 placed, 24 detections, `truth_connections {"checks": 9, "max": 0}`
   and `perception_connections {"checks": 9, "max": 0}`. The fake provider's fixed pixels make
   `match_error_m` (median 1.42 m, max 3.21 m) say nothing about a model.

```bash
libs/simhost/.venv/bin/outpost-host lock -- scripts/slow_loop_c9.sh live ~/.cache/rls/c9/live3 18954 ~/robotics-lab/vision-litellm.env --keep-frames --start 0,2.3,-1.5708 --goal 0.2,-0.4
```

That live command is the operator's to run; this stream ran its fake mode only.

The scratch folders named in sections 7 and 7a (`c9/live`, `c9/live2`, `slowloop-next`) were in a
session scratchpad that was empty after a session restart on 2026-12-26: the recordings and the kept
frames are gone, and what this page says of them is the record.

## 8. The profile names the model (built 2026-12-26, the operator's decision)

**Built.** One difference from the proposal below: a missing or unknown `model`, and a missing
`gateway` block, make the row `off`, not `failed`, so only goals that need perception are
refused (`perception_off`); a present block with a process that fails to start is still
`failed`. `model` has a provenance (`chosen`) as a new kind of profile leaf, `alias`
(`libs/runfile/src/runfile/profile.py`). `ev3-base-oak` names `robot-er2`.
`scripts/slow_loop_c9.py goal` stops (exit 3) unless the perception row is running. The
proposal as written:

The operator's decision: the robot's profile names which model the slow loop asks (project rule 1),
instead of the first alias of the installation's `gateway` block
(`libs/simhost/src/outpost_host/perception.py`, `_start`: `next(iter(gateway.aliases.items()))`).
The computer vision session's side takes any alias the block has.

- **The field.** `variants.sim.sensors.perception.model: "<alias>"`, a string, beside `segment`. It
  sits in the simulator's variant only, like the rest of the block (a remote model is the
  simulator's, ADR-0028 decision 6; the real variant that names one is refused already). The
  coordinate convention is not in the profile: it is the alias's in the gateway block
  (`gateway.aliases[alias]`), as the Workshop reads it, so one place holds each fact.
- **Validation.** In `libs/runfile/src/runfile/profile.py` the key is a non-empty string (the
  perception table at line 249), with `provenance.model` required like every number of the block.
  The alias being one of the gateway block's aliases cannot be checked there (the profile does not
  know the installation); the host service checks it in `Perception._start`, before the process
  starts: an alias not in `gateway.aliases` is a `failed` row that names the alias and the block's
  aliases, which refuses the goal `reader_refused` as a failed row already does.
- **Provenance.** `provenance.model: "chosen"`, the operator's choice, with `why` and `measured`
  saying which model the B2 and c9 runs used (`robot-er2`). The profile's checksum then covers the
  model, so a change of model is a new profile version and the run's evaluator profile copy shows
  which one asked; the call records already carry the alias and the provider's model id.
- **Absent.** Refuse. A fallback to the first alias is the hidden default this change removes: the
  same profile would ask a different model on a machine whose block lists the aliases in another
  order, and the run would still say `live`. With the field absent, the row fails with "the
  profile's perception block names no `model`" and `ev3-base-oak`'s profile gets `"model":
  "robot-er2"` in the same change.
- **Recommended:** the field, required, refused when absent or unknown. The change touches
  `profile.py` (the key), `robots/ev3-base-oak/profile.json`, `perception.py` and their tests, and
  `libs/runfile/tests/test_kit_variants.py` may need to allow the one new key; the Workshop and the
  gateway library are not touched.

## 9. From Mission Control: start the loop and read its score (built 2026-12-26)

**One command.** `scripts/slow_loop_mc.py` starts the whole stack in a scratch folder under
`~/.cache/robotics-lab-rounds/sl-<time>` and leaves Mission Control open for a person; it does not
touch `~/.config/outpost` or any service of the operator's.

```bash
# no paid call: the image-reading stand-in answers
python3 scripts/slow_loop_mc.py stand-in
# paid calls: the gateway's model (asks for a typed yes, says the cap first)
python3 scripts/slow_loop_mc.py live ~/robotics-lab/vision-litellm.env --gateway-base https://<the gateway>
# no browser: the same stack, the goal sent through Mission Control's API, the score read and printed
python3 scripts/slow_loop_mc.py stand-in --prove
# write the installation file and print what would start; start nothing
python3 scripts/slow_loop_mc.py stand-in --dry-run
```

It needs the programs' venvs (`make sync-perception sync-libs sync-gate sync-observatory
sync-mission-control`, and the meshes of `ev3-base`: `make ldraw-fetch build-robot ROBOT=ev3-base`);
it says which is missing. In order it starts: the stand-in gateway (stand-in only:
`slow_loop_c9.py fake-gateway`, the image-reading oracle of `apps/perception/tests/rehearsal`), the
host service, the Observatory and Mission Control, each on a free loopback port and each waited for
until it answers, then prints the address to open. It holds no simulator lock for the session: the
host service takes it for each bring-up, placement and take-down. Ctrl-C (or SIGTERM) takes the robot
down and stops exactly the processes it started, by their ids (SIGKILL only to one that is still
there after 15 s).

**The installation file it writes** (`<scratch>/installation.json`): `data`, `index`, `state` (short
names, `d` and `s`: a unix socket's path has a length limit); `observatory` (its address, for
Mission Control's worlds and runs pane); `environments` with the `ev3-base-oak` mujoco entry on the
host service's port; `robots.ev3-base-oak.registration`; and `gateway` with `base_url`, `key_file`,
`aliases {"robot-er2": "yx1000"}` and, for the stand-in only, `"stand_in": true`, which makes the
run say `stand-in` and not `live`. The alias must be the one the robot's profile names (`model`):
with no block or another alias the camera AI is `off` and says so.

**What a person does after `stand-in` (or `live`).**

1. Open the address it prints (Mission Control). Click `ev3-base-oak`.
2. Run it in the simulator, world `apartment-objects`, Bring up. The card shows "Camera AI on
   (robot-er2)", or "off: reason" or "failed: reason" (a failed one also says, beside Run now,
   that the goal will be refused).
3. Goal: a point, `0.2 -0.4`; start pose `0, 2.3, -1.5708`; the simulator's scene as the map; Run now.
4. When it ends, the runs pane ("Runs in the Observatory") shows the run with a "Camera AI" line (for
   a moment "Score not ready: the score is still being written"): asks, answers, found, matched,
   wrong, missed, the median and largest error in metres, and who answered ("stand-in, no AI model
   used", "real AI model", "a model call was made (a record from before the stand-in label...)" or
   "not stated"). "Score in the Observatory" opens the debrief page's "Camera AI" pane with the same
   numbers. The check sets no threshold: there is no pass or fail.

`--prove` does steps 1 to 4 through Mission Control's API (`POST /robots/ev3-base-oak/environment`,
`POST /goal-runs`, `GET /goal-runs/{id}`), then reads the score from the Observatory
(`GET /api/v1/runs/<key>/perception`) and from Mission Control's runs list, prints both, and exits
0 only for a scored run: 3 the camera AI was not on (no goal sent), 1 the robot or the goal did not
come to an end, 4 no score, 5 a stand-in run not labelled `stand-in`.

**What has been run.** 2026-12-27, `--prove` with the stand-in, on 6f6891c6 and this branch: exit 0.
Mission Control brought `ev3-base-oak` up in `apartment-objects`, the camera AI was on, the robot went
from (0, 2.3) to (0.2, -0.4), and the same score came back from the Observatory and from Mission
Control's runs list: 5 asks, 5 answered, 7 found, 7 matched, 0 wrong, 1 missed, median error 0.01 m,
largest 0.15 m, answered by the stand-in. It stopped everything it had started. Contracts:
`apps/mission-control/CONTRACT.md` "The camera AI", `apps/observatory/CONTRACT.md` `.../perception`.

**The paid run, 2026-12-27** (`live --prove`, on 3bc3131f, the operator's go): exit 0, the same
start and goal, `robot-er2` answering. 4 asks, 4 answered, 6 found, 6 matched, 0 wrong, 1 missed,
median error 0.01 m, largest 0.15 m, "real AI model" through the Observatory and through Mission
Control's runs list.

**What is missing, true today.**

- **One run with a real model is one run.** It says the path works with a real model's answers, in
  one world on one trip; it does not say how often that model is right. The stand-in's scores say
  only that the geometry, the timing and the plumbing are right.
- **No person has walked through the page's steps yet**; `--prove` uses the same API the page does.
- **The score arrives a moment after the run.** The referee writes `runner.json` beside `run.mcap`
  (6f6891c6) a moment after the file closes; older runs, runs the referee could not copy and batch
  courses never get one and read "no score: ... no runner.json beside the run". A rehearsal's
  `runner.json` from before the stand-in label says `live`: the Observatory says "a model call was
  made" for it, and "real AI model" only for a `live` record whose placed answers all carry
  `truth_pose_by`.
- **`live` needs the gateway's address from the person**: the key file is never opened by the script,
  so `--gateway-base` is given. The script cannot check the key's budget.
- **An `off` camera AI is not warned of before sending**: the referee decides which goals need
  perception (`hostsession.needs_perception`, none today), and Mission Control copies no list of
  them. Only `failed` is warned of, from the host row. The `off` refusal, when it comes, is the run's
  reason.
- **The camera AI's cap is the profile's** (`max_calls_per_goal`); Mission Control has no control over
  it or over the model, by design.
- **Free ports are chosen by binding and closing**: another program could take one between the
  choice and the start (the script then exits saying which program died).
