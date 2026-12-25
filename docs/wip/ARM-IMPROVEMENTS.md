# Arms in the lab: improvements to the rest of the lab

Status: **proposed, not decided.** What the arm work, the research and the posts suggest for the
lab's
other robots and views. These are items D1 to D7 of [the arm plan](ARM-PLAN.md) (its Track D); they
are not the plan's questions Q1 to Q15. Each item says what it is tied to, what the lab already has,
what is new, and its effort in sessions (a rough guess). Terms are in the plan's glossary. The lab
facts were read on 2026-12-25 and are named by symbol where one exists.

Each item is tied to a
post or to the research, says what the lab already has, and what is new.
Items D1 and D4 are cheap and independent of arms; D3 and D5 are medium; D6 and D7 wait on other
tracks.

**D1. The link and joint inspector, for the robots we have.** *Tie:* post 1 (a URDF viewer with a
link and joint inspector: position, quaternion, roll-pitch-yaw). *Have:*
`libs/web/body/inspector.js`
lists the parts with the joint and its value, `body.js` draws solid, x-ray and ghost styles from the
description, and `robot.js` computes every link's pose and clamps to the limits; the description has
each joint's axis and limits. *New:* a selected link's world pose as numbers with a copy button, and
the joint's axis and limits next to its value, for the NXT, the EV3 and the duck first. Same work as
A4's readout. *Files:* `libs/web/body/`, both apps' body views. *Effort:* about one session,
shared with A4. *Not known:* whether the lab's view has a view cube (the post's); not searched.

**D2. A gizmo to set a pose in Mission Control.** *Tie:* post 1's translate gizmo. *Have:* the robot
page's map takes a tap for a point goal (the map tap in Mission Control's `app.js`); a goal's
`start_pose` places a simulated robot (`runner.place`).
*New:* a plane-constrained gizmo (translate x and y, rotate yaw) that sets a **start pose** for a
simulated run and the point goal's `x, y`. A goal **heading** is not in a `point` goal today
(`params {x, y, frame}`), so the gizmo's rotation sets only the start's yaw; a goal heading would
change the navigator's behaviour, which AGENTS.md rule 5 compares before and after, so it is its
own change. *Needs:* A4's vendored file (the plan's Q8, the vendored gizmo file). *Effort:* about
one session.

**D3. A coverage map for the mobile robots.** *Tie:* post 5 (workspace analysis: a sweep over
cells, a reach map, tilt cones). *Have:* the Observatory draws the current sighting's field of view
on the floor from the belief pose (`apps/observatory/web/three/build.js`), the profile has each
sensor's `range_m`, `fov_deg` and `mount`, and the scene gives the free space the robot's
footprint can pass (`error_budget.terms.min_passage_width_m`). *New:* an offline sweep, the
runner's, that writes for a robot and a scene (a) the **reachable area**: cells the footprint can
reach from the start with its `lethal_m` ring and its minimum passage, and (b) the **sensor's
coverage**: cells a range sensor's cone can see from reachable poses, and the blind zones. Drawn as
an overlay on the Observatory's map and on Mission Control's. Named "coverage" and not "reach",
since
`footprint.reach_m` already means the walking reach. *Needs:* no hardware; the sweep shares A6's
grid and file design. *Effort:* about two sessions. *Gate:* a toy room with a known answer; the NXT
and EV3 maps compared with their challenge results where a robot failed for "no room to turn".

**D4. "NOT CHECKED" as a pattern.** *Tie:* post 5's NOT CHECKED box. *Have:* the lab says it in
prose (every document ends in "Not verified") and `libs/web/provenance.js` draws a footer of four
words: Real, Derived, Not shown, Example (UXS-003). "Not shown" is what a page could show and
leaves out; it is not what the page **claims without a check behind it**. *New:* a fifth word,
`notChecked`, **derived from data, not typed**: every number a page shows whose profile
`provenance` kind is `assumed`, and every environment whose registration `status` is `draft` or
`stale` (`runfile.registry.states_of`), with the reason. The arm's page then says "the gripper force
is assumed; the real environment is draft" with no author's help. *Files:*
`libs/web/provenance.js`, each app's call, UXS-003's amendment. *Reviewer:* the three apps share
the footer. *Effort:* about one session. *Needs:* the operator's yes on the plan's Q15 (a fifth
footer word), the operator's, since UXS-003 is the shared
design.

**D5. A robot-neutral replay check.** *Tie:* post 5's RUNS REPLAY. *Have:* the Observatory replays a
run visually; `robots/duck/src/duck/replay.py` re-runs the duck's perception code on a recorded
run and says `REPLAY PASS` when nothing the navigator derived differs from the log (ADR-0014);
RFC-0051 compares two evaluations. *New:* the same check for any robot's navigator through the
runner, and for the arm: re-run IK on the recorded tool targets and compare the joint targets. It
finds a decision that depended on something the run did not record. *First step:* look whether
`navcore` already has one: `replay` appears in six `navcore` files and in the runner and none was
read to see if it is a command. *Effort:* about two sessions. Lower value than D1 to D4.

**D6. Gemini pointing in the Workshop's detections view.** Part of Track B's experiment ([the
protocol](ARM-GEMINI-EXPERIMENT.md)),
after the computer vision session lands the view's last changes.

**D7. An arms lesson, in RFC-0049's style, with charts.** *Tie:* the reach map and the inferred IK
behind post 1. *Have:* lessons are folders under `lessons/` with levels, inputs that come from a
sensor page's facts or the stream, formulas, examples with tolerances, charts from the API
(`:::chart NAME`) and a lint that "prose never types a value". *Gap found:* `lesson.json`'s
`sensors` list must be non-empty (`apps/workshop/src/outpost_workshop/lesson.py`), and a lesson's
inputs come from a **sensor** page. An arms lesson names a robot. The plan's Q15 offers two options:
(1) amend RFC-0049
so a lesson may apply to a robot, listed on the robot's page and on Learn, with an input source
`from: "profile"` for link lengths and limits (recommended); (2) invent a sensor page for the
servo's encoder, which a joint angle is. *Content:* forward kinematics (a planar two-link chain:
`x = l1 cos q1 + l2 cos(q1 + q2)`), analytic inverse kinematics (the law of cosines, elbow up and
down), the Jacobian and damped least squares, singularities, and the workspace as the reach map
chart, every number the SO-101's own. *Checks:* examples with tolerance, like the other lessons.
*Needs:* A1, A2, A6 for the numbers; the Workshop is the computer vision session's area (the plan's
"Order" section).
*Effort:* about two sessions.
