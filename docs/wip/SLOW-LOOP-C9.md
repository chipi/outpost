# RFC-0053 step c9: the capped live run, prepared and proved at no cost

**Date:** 2026-12-26. **Status:** the live run is **not run**. Everything below the live commands was
run with the gateway library's fake provider on loopback: no paid call was made and none is made by
anything in this file until the operator runs the live command.

The order (the operator, step c9 of
[RFC-0053](../rfc/RFC-0053-the-model-gateway-runner-and-host-side.md)): one goal on `ev3-base-oak` in
`scenes/apartment-objects`, the gateway's vision model on rendered frames, at most 50 calls,
labelled `build.remote: live`, the result a report and not a record.

## 1. What changed to make it possible

| Change | Where |
| --- | --- |
| One gateway configuration. The host service reads the installation's `gateway` block (the Workshop's, [RFC-0055](../rfc/RFC-0055-the-workshops-model-tools.md) section 1) and gives the perception process `--gateway-base`, `--model` (the block's first alias) and `--coords` (that alias's convention) as arguments and `key_file` as `OUTPOST_MODELGATE_KEY_FILE_VISION`, a path. The service's own variable is no longer read. No `gateway` block is a failed `perception` row. The private model table is deleted. | `libs/simhost/src/outpost_host/perception.py`, `apps/perception/src/outpost_perception/gatewayconf.py`, `cli.py` |
| A placement no longer removes the image face's socket. `mujoco.stop`, which every `runner.place` runs, unlinked it, and the face (a process of its own, kept running) was left with a socket nobody could reach: the perception process answered `no_frame` for the whole goal. Found by this run; the repro is in `libs/simhost/tests/test_image_face.py`. | `libs/simhost/src/outpost_host/mujoco.py` |
| The two RFCs say it: RFC-0053 3.3 and RFC-0055 section 8 each had the perception process on the service's own environment variable. | `docs/rfc/` |

RFC-0053 3.3 and RFC-0055 section 8 did not conflict with each other (both put the path in the
service's environment for the perception process); the change is the operator's order of
2026-12-26 and both now say so.

## 2. What the zero-cost run showed

Run 2026-12-26 under `outpost-host lock` (it waited for the lab's lock, held by another job, and
took it when it was free), on a scratch installation and a scratch `outpost-host serve`,
`scripts/slow_loop_c9.sh fake <dir> <port> 3`. Three runs: the one that found the socket, then cap 3
and cap 50 after the fix, then the committed script once more (cap 3, below).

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

1. **`ev3-base-oak`'s library profile has no `perception` sensor** (RFC-0053 c4 says it names one;
   `robots/ev3-base-oak/profile.json` on main has none, only the test fixture does). With the library
   profile the host service starts no perception process and the run is a plain goal. The live run
   below therefore runs on a **scratch profile store**: the library profile plus a `perception`
   block in `variants.sim` (`scripts/slow_loop_c9.py prepare`), with `max_calls_per_goal` set to the
   cap. Its numbers are the fixture's (`chosen`, `assumed`); the cubes' vocabulary is one kind,
   `cube` (the scene's four objects are all `kind: cube`, and the check pairs a detection with an
   object of its own kind). **Whether the block goes in the library profile is the operator's
   decision.**
2. **The cap is the profile's number only.** RFC-0053 3.9.3 recommends the goal's own time over
   `period_s`; the referee does not send `max_s` (`libs/runner/src/outpost_runner/navapi.py`,
   `PartRecording(self.perception["control"])`), so `max_calls_per_goal` is the cap.
3. **`build.remote: live` is not written.** The official run's `build` is
   `brain@...+ctrl@rules@1+walker@unknown+sim@unknown+tof@off-s0`; only `perception_check.remote`
   says `live`. The live report must say it in words.
4. **The near goal is short.** The default goal, 1 m from the start, was reached in about 12 s: 3 to
   4 calls, not 50. A farther goal (not tried) would take more.

## 4. The live run: NOT RUN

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
libs/simhost/.venv/bin/outpost-host lock -- scripts/slow_loop_c9.sh live ~/.cache/rls/c9/live 18954 50 ~/robotics-lab/vision-litellm.env
```

What it does, in order: `prepare` (scratch installation, scratch profile store with the cap 50, the
gateway block); `outpost-host serve --bind 127.0.0.1:18954` (its pid kept); `outpost-host up
ev3-base-oak mujoco --scene apartment-objects`; `runner.place` at `(0, 2.3, 1.5708)`; one
`goal.start` to the referee (point `(1.0, 2.3)`, `map_mode: scene`); the evidence lines; `down`; the
service stopped by its pid. The paid calls are the perception process's, at most 50 (the profile's
cap, then `goal_cap`), 3 s apart, one in flight at a time; the key's own budget (RFC-0052 section 5)
is the second limit.

Read afterwards, in the scratch folder `~/.cache/rls/c9/live`:

- `state/host/ev3-base-oak-mujoco/nav/<run>/runner.json`: `perception_check`, `truth_connections`,
  `perception_connections`;
- `data/runs/ev3-base-oak/apartment-objects/<run>/run.mcap`: the `answers` and `calls` parts
  (`cost_usd` of each call is in the `calls` records);
- `state/host/ev3-base-oak-mujoco/outpost-perception-ev3-base-oak.log`: the process's own lines.

The report says: this was one goal on a simulator, `build.remote: live` (written by hand, see 3.3),
a scratch profile block (3.1), a clean depth (RFC-0053 Q44, so the numbers are optimistic), and the
check's numbers are read, not compared as arms (3.8.6). It is not a record and is not kept as one.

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
