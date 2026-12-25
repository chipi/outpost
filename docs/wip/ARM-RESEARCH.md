# Robotic arms in the lab: a research note (2026-12-25)

Status: **research input to [the arm plan](ARM-PLAN.md), kept as it was written.** Some of its claims
were checked against the code and the web afterwards; the table just below lists what was wrong
or left open. Where this note and the plan disagree, the plan wins.

## Corrections made by the plan (checked 2026-12-25)

The plan checked what section 7 left open. Each row says what this note claimed and what the check
found; the stale lines below are marked with their row. The evidence is in [the steps page](ARM-STEPS.md#what-the-check-found).

| # | This note said | The check found |
| --- | --- | --- |
| 1 | Menagerie "has no SO-101" (sections 4 and 7) | It has `robotstudio_so101`: Apache-2.0, 19 STL meshes, added 2025-12-18, last changed 2026-09-27, derived from the open SO-ARM100 repository's SO-101 MJCF. `trs_so_arm100` is the SO-100 |
| 2 | "ADR-0016's joints ... A run needs a joint-trajectory channel" (section 5) | The joints are already signals (`joint_<name>`, radians). Only a channel for object poses (the cube's truth) is new |
| 3 | `drive: "none"` plus a `manipulator` block (section 5) | `none` also makes Mission Control refuse every goal on the robot (`409 no_drive`), so an arm that takes goals needs that refusal made kind-aware |
| 4 | MuJoCo host "a new kind or a mode" (section 5) | The two LEGO kinds are one `mujoco` kind with the gate program as a parameter (ADR-0040 decision 10); an arm is most likely a third gate program of it, not a fourth kind. The kind's truth reader is a base pose |
| 5 | "The lab's three.js is vendored with only `OrbitControls`" (section 1) | True. three.js is r187 (MIT); `TransformControls.js` is in its `examples/jsm/controls`, 51878 bytes at the head of its repository |
| 6 | mink "one new dependency" (section 4) | mink 1.5.0 (Apache-2.0, 2026-12-20) needs Python 3.11 or later, `mujoco >= 3.10.0` (the lab pins 3.10.0) and `qpsolvers[daqp]`: three new packages, in a project of the arm's own |
| 7 | LeRobot licence "believed Apache-2.0" (section 7) | The repository's licence field says Apache-2.0 |
| 8 | The SO-101 price (section 6) | The open design repository's bill of materials totals $229.88 for a leader and a follower and $121.94 for a follower, parts only, to be 3D-printed; assembled kits are dearer |
| 9 | The servos "give position only" (section 6) | Not verified: the STS3215 servos are said to report load, temperature and voltage. The first unit settles it |

Scope: five Instagram screenshots from @open.the.pod.bay.doors, web research, and a read of the repo
at the time. No code was touched.

## 1. What the posts show, and what likely does it

**Not used by the plan, except as ideas:** this section's guesses about the posts' software.

I could not open the posts. Everything below comes from your screenshot descriptions and is
inferred, not confirmed.

| Feature | Likely software |
| --- | --- |
| URDF viewer, translucent arm, rotation gizmo, link/joint inspector (position, quat, RPY), grid | three.js with [urdf-loaders](https://github.com/gkjohnson/urdf-loaders) (Apache-2.0, from NASA JPL, 827 stars) and three.js TransformControls |
| Translate gizmo at the tool, view cube | TransformControls plus a view-cube widget |
| 7-DOF arm, TARGET / JOINTS tabs | an IK solver (a numeric, damped-least-squares kind) behind a target gizmo |
| DETECT / PICK, model selector `gemini-robotics-er-2-preview` | Gemini Robotics-ER: image in, points or boxes out, mapped to a table plane |
| Workspace analysis, 25 maps, reach map (radius x height, 102 cells), pick area, tilt cones | offline sweep: for each cell, try IK with the tool tilted, record success and joint margin. A home-made grid sweep; no standard tool is implied |
| NOT CHECKED box, RUNS REPLAY | the author's own honesty panel and run log |

Close to what the lab has: Mission Control and the Observatory already draw a robot's links from its
description (`libs/web/body/body.js`, `robot.js`), with a parts list and joint values
(`inspector.js`). The lab's three.js is vendored with only `OrbitControls`
(`libs/web/vendor/controls/`). A TransformControls file would be new vendored code. It ships with
three.js (MIT; license not re-checked here). (Corrected: row 5 of the table at the top.)

## 2. What the A7 is (the weak part)

I did not verify it. Searches for "CubeMars A7" found no CubeMars product page and no post. The
search engine returned the LinkerBot "LinkerArm A7", a different 7-axis arm for dexterous hands
([humanoid.guide](https://humanoid.guide/product/linkerarm-a7/)). The nearest real match is a
student project, a [7-DOF arm on CubeMars AK60-39 and AK45-36
actuators](https://github.com/tgautam22/7dof-arm): SolidWorks to URDF, ROS 2 and MoveIt 2, no
license shown, no mention of "A7". CubeMars does publish [AK-series ros2_control
work](https://discourse.openrobotics.org/t/cubemars-ak-series-ros2-control-hardware-interface/39835).
So: AK actuators are plausible, a public URDF or code for the A7 was not found, and the app's stack
is a guess. Ask the author.

## 3. Gemini Robotics-ER

Source: [Google's robotics overview](https://aistudio.google.com/docs/robotics-overview).

- Current models: `gemini-robotics-er-2-preview` and a `-streaming-preview` (Live API). ER 1.6 is
  deprecated 2026-08-31.
- It does pointing and detection (normalised [y, x], 0-1000, with labels), video tracking, boxes,
  trajectory planning, code execution on images, and multi-step task orchestration through custom
  robot APIs.
- Pricing: free tier (data used to improve Google products). Paid: $1.00 in / $5.00 out per 1M
  tokens through 2026-12-31, doubling on 2027-01-01; batch is 50% off. Google says users own robot
  safety.
- Likely use in the app: DETECT sends the camera frame and gets points for cubes; PICK maps a point
  to table coordinates and then IK. This is a guess.
- Fit: a cloud, preview, non-deterministic model. Under ADR-0028 it could only be an optional
  perception or planning plugin in the simulator, with the rules and the navigator's guards behind
  it, a checksum-style identity (an API model name is not one, so ADR-0028 decision 2 needs an
  amendment), and operator promotion. Use the free tier only for non-sensitive scenes.

## 4. What to borrow, ranked by value for cost

1. **MuJoCo Menagerie arms.** Per-model licences (Apache-2.0 for Franka FR3, BSD-3 for UR and KUKA,
   others MIT). It has UR5e, Franka, Kinova Gen3, ALOHA, xArm7, PiPER and `trs_so_arm100`; it has no
   SO-101 ([repo](https://github.com/google-deepmind/mujoco_menagerie)). The lab's host kind is
   already MuJoCo. Cost: low. Value: highest. (Corrected: row 1 of the table at the top.)
2. **robot_descriptions.py**: Apache-2.0, 220+ descriptions (90+ arms), loaders for MuJoCo,
   Pinocchio, yourdfpy ([repo](https://github.com/robot-descriptions/robot_descriptions.py)). Use it
   to fetch models in a script, not as a runtime dependency; the lab commits model files in
   `robots/<robot>/`.
3. **mink** for IK: Apache-2.0, v1.5.0, 1.7k stars, built on MuJoCo, differential IK as a QP with
   limits and collision avoidance ([repo](https://github.com/kevinzakka/mink)). It runs inside the
   host's MuJoCo; the best IK fit. Cost: one new dependency, which you must approve. (Corrected: row
   6 of the table at the top.)
4. **Reach map (post 5).** Written by us: sweep IK over a grid, store the result in the arm's
   registration or a run, draw it in the Workshop. Value: high, it is the post's best idea. Cost:
   medium. It borrows the idea only; no library was found for it.
5. **Link/joint inspector with gizmo (post 1).** The lab's `inspector.js` and `body.js` already list
   parts and draw links. Add TransformControls and a pose readout. Cost: low to medium. urdf-loaders
   adds little because the lab has its own link posing (`linkPoses`); it is worth reading for
   joint-limit and mimic-joint handling. ADR-0032 ("the Observatory draws with three.js only")
   should be checked before adding any viewer dependency.
6. **LeRobot** ([repo](https://github.com/huggingface/lerobot), 29.7k stars, SO-101 and ACT,
   Diffusion, SmolVLA policies; licence not shown in what I fetched, believed Apache-2.0): borrow
   the dataset and policy format later, for learned controllers (v2-c at the earliest). (Corrected:
   row 7 of the table at the top.) (Corrected: row 7 of the table at the top.)
7. **pinocchio** (BSD-2, 3.9k stars, `pip install pin`,
   [repo](https://github.com/stack-of-tasks/pinocchio)): FK, IK, dynamics. Heavier than mink; only
   if we leave MuJoCo. **ikpy** (Apache-2.0 per its page, pure Python, URDF/MJCF chains,
   [repo](https://github.com/Phylliade/ikpy)): the cheapest IK for a first demo, a poor fit for
   limits and collisions.
8. **MoveIt 2** (BSD-3, ROS 2, OMPL, CHOMP, STOMP, [repo](https://github.com/moveit/moveit2)): the
   standard, but it drags ROS 2 in, which conflicts with ADR-0001/0018's stance; borrow its ideas
   (named poses, planning scene), not the stack. **cuRobo** (Apache-2.0, needs CUDA, v2 rewrite,
   [repo](https://github.com/NVlabs/curobo)): GPU motion planning on the DGX; later, if ever.
   **TRAC-IK and OMPL** licences I did not check.

## 5. How an arm fits the core model

- **Library.** `robots/<arm>/registration.json` with a profile and a MuJoCo model. `body.drive:
  "none"` already exists (bench-rig, `NO_DRIVE` in `libs/runfile/src/runfile/profile.py`) and
  forbids a `locomotion` block. Add a `manipulator` block: joints (name, type, axis, limits, max
  velocity), the tool frame, payload, a named home pose. Every value there comes only from the
  profile (AGENTS rule 1), with `provenance` as the other profiles do. Real vs sim variants stay as
  in RFC-0044. (Corrected: row 3 of the table at the top.)
- **Simulator.** MuJoCo is a host kind (`libs/simhost/src/outpost_host/kinds.py`, `mujoco.py`;
  `libs/mujoco`). Its world is built around a drive base and sensors (`MjWorld`). An arm needs a new
  kind or a mode: position-controlled joints, a table scene, cube bodies. Do it as a kind, per
  ADR-0027 decision 1. (Corrected: row 4 of the table at the top.)
- **Goals.** `KINDS` in `libs/missions/src/missions/goals.py` is `point, go_to_object, go_to_area,
  explore, inventory`. Add `reach` (a tool pose), `pick` (an object id or a point) and `place` (a
  pose or area), each with its `done_when` and `must_not` (a joint limit, a table touch, a
  held-object drop). `libs/runner/CONTRACT.md` (v1.12) is navigation-shaped: `hello.kinds` can
  already say a navigator takes only these kinds, so the contract bump is additive (new kinds, a
  `joints` and `tool` state in `goal.status`, a grasp state). Keep the same
  `goal.start/status/cancel/break` methods.
- **Truth (ADR-0022).** Joint states and the tool pose are what a real arm gives (encoders), so they
  go to the navigator. The cube's true pose and the contact are the truth, the runner's alone, for
  the verdict (placed within X mm). Gemini or any detector sees camera images only, never the scene
  file.
- **Observatory.** ADR-0016's joints and the joint anomalies (`joint_overload`, `joint_tracking`,
  `motor_hot`) already exist in the viewer. A run needs a joint-trajectory channel and a tool-pose
  channel; this must be checked against the run format (ADR-0007). (Corrected: row 2 of the table at
  the top.)
- **Open design question for you.** An arm is not a "navigator" with a footprint and a map. Several
  profile blocks (`footprint`, `error_budget`, `looking`) are navigation-shaped. Whether to relax
  them for `drive: none` robots or add a robot type (ADR-0035) is a decision I have not worked
  through.

## 6. Phased plan

**v2-a: a sim arm, view, inspector, reach map.**

- Pick one Menagerie arm. I suggest `trs_so_arm100`, small and matching the real arm you would buy,
  or UR5e/Franka for the best-tested models. (Corrected: row 1 of the table at the top.)
- Add the registration and the `manipulator` profile block, the MuJoCo arm kind, joint sliders and
  the TransformControls inspector in the body view, and an offline reach map.
- Needs from you: the arm choice; approval of the profile-format change (an RFC, as RFC-0042's
  amendment did for `none`); a vendored TransformControls (check ADR-0032).

**v2-b: IK, pick and place.**

- Add mink, the `reach/pick/place` goal kinds, cube scenes, and a contract bump.
- Optional: a Gemini ER detector plugin, simulator only (ADR-0028 decision 6), under an amendment
  for non-checksum models.
- Needs from you: approval of `mink` (new dependency); the goal kinds' shape; whether a cloud model
  may be used at all (a Gemini API key, a paid-tier cost, and privacy); a before/after comparison
  (AGENTS rule 5) of IK settings.

**v2-c: a real cheap arm.**

- Real arm candidates, price evidence given:
  - SO-101: about $122 for a follower, about $230 for a leader and follower, from the [open design
    repo](https://github.com/TheRobotStudio/SO-ARM100) (Apache-2.0, includes URDF and MJCF);
    assembled kits about $220-299
    ([Seeed](https://www.seeedstudio.com/SO-101-Assembled-Kit-Pro-p-6691.html),
    [CNX](https://www.cnx-software.com/2025/05/02/so-arm101-open-source-dual-robotic-arm-kit-works-with-hugging-faces-lerobot/)).
    Cheapest, and LeRobot supports it.
  - myCobot 280: $499 to $759 by variant (retailer listings).
  - AgileX PiPER: $1,999 on one listing, up to about $3,500 on others. In Menagerie.
  - UFactory Lite 6: from $2,999, $3,639 with kit and grippers
    ([RobotShop](https://www.robotshop.com/products/ufactory-6-axis-robot-arm-lite-6-kit)). Better
    build, not cheap.
  - CubeMars AK-based arm: I found no price and no kit. Only actuators and the student project
    above.
- Needs from you: the purchase; the "real" environment entry; your go before any real move (AGENTS
  rule 6); a safety review before any learned controller on it (ADR-0028 decision 6). The SO-101's
  bus servos give position only, so "joint torque" truth would be missing. (Corrected: row 9 of the
  table at the top.)

## 7. Not verified

- The posts themselves, the A7's identity, its actuators, any published code, and the app's stack.
  All inferred or unfound.
- Gemini ER's trajectory output format, rate limits, and Vertex pricing (one third-party calculator
  gave $0.30/$2.50 for ER 1.5; not confirmed).
- Licences of TRAC-IK, OMPL, three.js TransformControls, and LeRobot (the last I only believe is
  Apache-2.0).
- That ikpy is Apache-2.0 is from its repo page as fetched; I half-recalled otherwise and did not
  cross-check.
- Retailer prices vary and were read from search snippets; the CubeMars arm price is unknown.
- That the SO-101 has a working MuJoCo model of good quality (the repo says URDF and MJCF exist; I
  did not open or run them). Menagerie has SO-100 only. (Corrected: row 1 of the table at the top.)
- Repo reads were skims: I did not open RFC-0021, RFC-0028, the Mission Control robot page,
  `mj_world.py` beyond its signature, or the run format. The core-path mapping above is therefore a
  design sketch, not a checked fit.
- Nothing was run.
