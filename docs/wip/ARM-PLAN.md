# Arms in the lab: the plan

Status: **proposed, not decided.** This plan brings robot arms into the lab: first in the
simulator, then one cheap real arm, with one model gateway through which a vision or planning model
such as Gemini Robotics-ER 2 can help. Sixteen decisions are yours (next section). Nothing is
built. The detail is on companion pages: [the steps](ARM-STEPS.md), [the model gateway's
contracts](ARM-MODELGATE.md), [the Gemini facts and first experiment](ARM-GEMINI-EXPERIMENT.md),
[improvements to the rest of the lab](ARM-IMPROVEMENTS.md) and [the research
note](ARM-RESEARCH.md). The ask and the sources are at the end.

## What you decide

Reply "go with the recommendations", or name the exceptions. **Q1, Q2, Q4 and Q5 block the first
step (A0, the RFC); Q3 blocks A1.** The rest wait for their step. Q2 is answered after step S0,
the grasp probe, which comes first.

Terms used below:

- **SO-101:** a low-cost open-source robot arm (5 joints and a gripper) that you would buy.
  **Leader and follower:** two such arms; you move the leader by hand and the follower copies it.
- **Menagerie:** a public collection of MuJoCo robot models (Google DeepMind), each with its
  licence.
- **MuJoCo:** the physics simulator the LEGO robots already use.
- **IK (inverse kinematics):** computing the joint angles that put the arm's hand at a pose.
- **Reach map:** a picture of where the arm's hand can go, made by trying IK over a grid.
- **Profile:** a robot's description file; its **blocks** are sections of it. The **manipulator
  block** would hold an arm's joints, limits and gripper.
- **Plugin interface:** a named capability a profile must declare before it may have a matching
  block (today `locomotion`, `range_sensing`).
- **Gate program:** the small program between a robot, simulated or real, and the lab's tools; it
  takes commands, reports state, holds the one **lease** (the exclusive right to drive) and obeys
  **STOP**.
- **Kind (host kind):** the lab's name for a type of simulator (`pollen-duck-sim`, `mujoco`,
  `real`).
- **Core path:** the one route every robot runs: bring-up by the host service, placement by the
  runner, a navigator driving through the gate, the run recorded.
- **Truth:** what a simulator knows and a real robot does not (a cube's exact position). Only the
  runner reads it (ADR-0022).
- **Goal refusal:** Mission Control's check, before a run, that the robot's navigator takes the
  goal's
  kind and can enforce its guardrails (`capability_refusal`).
- **Seam 7:** the camera interface a navigator asks for detections (`camera.detect`).
- **`libs/armcore`:** the planned shared library that plans an arm's motion, as `navcore` does for
  driving.
- **LiteLLM:** the homelab's OpenAI-compatible gateway to models; it hands out per-project keys with
  a budget, which you mint.
- **Model gateway:** the planned library through which the lab calls any model; a **segment** is one
  capability in it (vision, planning, language); a **perception process** is a small program a
  navigator asks for detections, which holds the key so the navigator does not.
- **Replay:** answering a model call from a recording, with no network call.

| # | Question | Options | Recommended | If you say no | Blocks |
| --- | --- | --- | --- | --- | --- |
| Q1 | Do arms join the lab's core model (AGENTS.md: "a library of robots", driven in simulators first)? | yes, you add one line there; no, a side project | yes | Arms stay off the lab's one route for robots, which the repository's rules call a gap. The plan shrinks to the model fetch and the improvements | A0 |
| Q2 | Which arms? Answer after S0 | first: SO-101, UR5e or Franka FR3; second: UR5e, Franka or Kinova Gen3 | SO-101 first (it is the arm you would buy), UR5e second | A first arm that is not the one you buy loses the "same arm in simulator and on the desk" gain. With no second arm, nothing shows the shared arm code works for more than one arm | A0, A10 |
| Q3 | Model files: commit them or fetch them? | commit about 18 MB of STL meshes for the SO-101; or pin a Menagerie commit and checksums, fetch and build, as for the duck | fetch | The repository grows by about 18 MB per arm and the habit of no mesh files in git ends | A1 |
| Q4 | How does the profile describe an arm? | a `manipulator` block, a new plugin interface, and the arm's navigator declaring its goal kinds so the goal refusal already decides; or a new "fixed base" drive value, which still needs the same adapter change | the first | The second gives a field about wheels a non-wheel meaning and saves no work | A0, A2 |
| Q5 | Where does the arm's simulator run? | as a third gate program of the existing `mujoco` kind; or as a new kind | the gate program | A new kind means more code, a second host contract to keep and repeated bring-up code | A0, A3 |
| Q6 | Where is the reach map shown? | the Workshop (as you asked; needs an amendment to its RFC); Mission Control's robot page; the Observatory | the runner writes it, Mission Control shows it first (a target can be marked reachable while dragged), the Workshop shows sensor coverage | Workshop first needs the RFC amendment (it is the sensors' app) and loses the live "reachable" mark | A6 |
| Q7 | IK solver and where the arm code lives | mink (adds three packages, needs Python 3.11, kept in its own virtual environment) with a shared `libs/armcore` from the start; or the same inside the SO-101's folder until a third arm; or ikpy; or our own solver | mink with `libs/armcore` now. This departs from ADR-0031 (generalise at three cases; here two) and needs an ADR-0035 amendment (one navigator for every robot) | ikpy is weak on limits and collisions; our own solver is about a day with no collision avoidance; code kept in the SO-101's folder costs a session to extract later | A7 |
| Q8 | Vendor three.js's `TransformControls.js` (MIT) for a drag handle? | yes; no | yes | No gizmo: targets are typed as numbers and the "set a pose by dragging" improvement is dropped | A4 |
| Q9 | Goal kinds, and a site rule the arm cannot meet | kinds: `reach`, `pick`, `place` apart, or one `manipulate`; `pick` by a point first. Site guardrails: the arm declares `max_speed` enforceable (its joint speed limit), or Mission Control's merge skips a guardrail that does not apply | three kinds; a point first; declare `max_speed` enforceable (the refusal of an unenforceable guardrail stays as ADR-0024 says) | Without it a site `max_speed` refuses every arm run. Skipping non-applicable guardrails changes a rule every robot shares | A8 |
| Q10 | What does STOP do to the real arm? | hold the present position and end the lease; or torque off | hold; "limp" is a separate action | Torque off drops an SO-101 under gravity onto the table or itself | A3 test, Track C |
| Q11 | May a cloud model be used, and what data may leave the lab? | no; yes in the simulator on rendered frames (free tier); also recorded real frames and run text (paid tier) | simulator and rendered frames first; real frames and text are your call, since Google asks the models be run away from identifiable persons and the language segment sends run text such as the site's layout | Track B is dropped; the gateway can still serve open models. Real frames need the paid tier and a privacy decision of yours | B2 |
| Q12 | The model gateway's route and ADRs | LiteLLM plus a native adapter for ER 2 (recommended; untested); LiteLLM only; direct to each provider. Write the ADR "one model gateway, segmented by capability" and the ADR-0028 amendment. Move Mission Control's existing LLM planner onto the gateway, or exempt it | LiteLLM plus the adapter; both ADRs; move the planner | Without the ADRs, each next model integration decides its own route; an exempt planner keeps calling a model with no record and no budget | B1 |
| Q13 | First segments, models and budget; what planning returns | vision first, planning in the simulator after pick works, language later; vision models ER 2 with the gateway's Qwen3-VL as comparator; $5 cap per segment key; planning returns tool poses (IK stays the navigator's) or joint angles | that order, those models, $5, tool poses | No comparator: the experiment cannot say if ER 2 beats an open model. No cap: a loop can spend without limit | B2, B5 |
| Q14 | How are calls recorded and keys held? | the gateway returns each call's record and its caller writes it (the library imports nothing of the lab); or the library writes it using `runfile`. Key: a file whose path alone is in the environment and which only the perception process reads; or an environment variable | caller writes; key file | A library that imports `runfile` needs a boundary row and forbidden truth modules; an environment key is easier to leak | B1 |
| Q15 | What to buy | an SO-101 leader and follower pair (parts $229.88, printed by you; or an assembled kit, about $220 to $299); or a follower only ($121.94) | the pair; a kit if you would rather not print | A follower only saves about $108 and leaves no leader for demonstrations or posing by hand | Track C |
| Q16 | Improvements to the rest of the lab | yes to both: let a lesson apply to a robot (amend RFC-0049), and add a fifth page-footer word "not checked" derived from data (amend UXS-003); or no | yes to both | The arms lesson and the footer word are dropped; the other improvements stand | D4, D7 |

## 1. Goal, users, scope

**Users.** The operator, who builds and runs the lab; the robotics lab session, which reviews shared
areas; agents working in the repository under its rules.

**Main uses.** (1) See an arm in the simulator and in the lab's 3D views. (2) Set a `reach`, `pick`
or
`place` goal in Mission Control and get a verdict from the simulator's truth. (3) See what the arm
can reach. (4) Try a vision model on the lab's own frames, with a record of every call. (5) Later,
move one real SO-101 on the desk with the operator present.

**In scope.** Track A (arms in the simulator), Track B (the model gateway), Track C (one cheap real
arm), Track D (improvements the arm work suggests for the other robots and views).

**Not in scope.**

- A second way to run a robot: an arm that works only in a test or script is a gap in the core path
  by AGENTS.md's rule, and this plan adds none.
- ROS, MoveIt or cuRobo (ADR-0001, ADR-0018); a learned arm policy (ADR-0028 decision 6); any model
  in a real arm's loop before the safety review; robot hardware moved, bought or calibrated by an
  agent (AGENTS.md rule 6); Gemini Robotics-ER 2's streaming endpoint.
- Changes to the computer vision session's files while it runs (Order, below); changes to the
  navigator contract for a navigator that takes no arm goal.

## 2. Track A: arms in the simulator

**What the check changed.** The research left four things unread; reading them changed the fit
(evidence on [the steps page](ARM-STEPS.md)): Menagerie has the SO-101; "no drive" blocks goals
through an adapter attribute, not the profile; the `mujoco` kind assumes a driven base; joints are
already in a run and only the cube's truth is new.

| Step | Builds (one sentence) | Needs first | Blocks on | Sessions |
| --- | --- | --- | --- | --- |
| S0 | A throwaway script that tries to lift a 25 mm cube with the SO-101 in MuJoCo, outside the core path | your go to fetch one public model into a scratch folder | none | 0.5 to 1 |
| A0 | One RFC recording the answers, plus amendments to ADR-0035, ADR-0040, ADR-0007 and the camera contract | S0's result | Q1, Q2, Q4, Q5 | 1 to 2 |
| A1 | The SO-101 model fetched by pin and built into a description and a checked FK fixture | A0 | Q3 | 1 |
| A2 | The registration and profile with a `manipulator` block and its plugin interface | A0 | Q4 | 1 to 2 |
| A3 | The arm's gate program, the simulator world and the host change, run through the core path | A2 | Q5, Q10 | 2 to 3 |
| A4 | Joint inspector with pose readout and a drag gizmo in the 3D views | A1 | Q8 | 2 |
| A5 | The Mission Control arm adapter, its goals and the page's hand-drive and goals split | A2, A3 | Q4 | 1 to 2 |
| A6 | `outpost-runner measure reach`, the reach-map file and its view | A7 | Q6 | 2 |
| A7 | IK with limits in `libs/armcore` | A2 | Q7 | 1 to 2 |
| A8 | Goal kinds `reach`, `pick`, `place` and navigator contract 1.13 | A0 | Q9 | 2 |
| A9 | Pick and place with a table and cubes, the arm evaluator and the cube's truth channel | A3, A7, A8 | none | 3 to 4 |
| A10 | The UR5e through the same path, then the SO-101's `real` entry | A9 | Q2 | 1 to 2 |

**Done when (Track A).** Recommended for you to confirm:

- S0: the SO-101 lifts a 25 mm cube in **8 of 10** tries.
- The SO-101 passes all five stages of the core path (`make test-core-path ROBOT=so101 ENV=mujoco`).
- A pick and place run has `truth_connections` 0 and the evaluator says the cube was **placed within
  15 mm** of its target (about 60 percent of the cube's width; a guess to be set by S0's numbers),
  in 8 of 10 runs.
- The duck's, the NXT's and the EV3's before-and-after runs (AGENTS.md rule 5) are unchanged.

**After S0: stop or go.** If fewer than 8 of 10 tries lift the cube, **stop A0 to A9**. You then
choose: another arm (the UR5e or Franka, whose grippers are better tested), another gripper (the
`robotiq_2f85` model in Menagerie), or reach-only (no pick and place; A9 and the cube's truth
channel drop out). Q2's final answer comes after this.

## 3. Track B: one model gateway, Gemini Robotics-ER 2 first

Your direction: "a generic gateway and then segments per capability inside". One library,
`libs/modelgate`, is the lab's route to any model; pages and navigators never call a provider. The
homelab's LiteLLM is its transport; a small native adapter reaches ER 2, which is documented on
Google's own endpoint and not on any OpenAI-compatible route found. Each segment has a typed
contract that no model's format leaks into, and a model registers to segments through a thin
adapter (prompt template, output parser, coordinate convention).

| Segment | Does | First use | Notes |
| --- | --- | --- | --- |
| Vision | detect boxes, point, describe (segment, if a model offers it) | the Workshop's detections view, then the arm's pick | answers in the frame's pixels with the frame id |
| Planning | propose tool poses and steps for pick and place | the arm's pick and place, simulator only | a proposal the arm side checks (reach map, keep-out, IK); never the last word |
| Language | explain a run or answer a lesson question | deferred to a later RFC | beside RFC-0050's rule-based debrief, never replacing it |

**Shared by every segment:** every call recorded in the run; **replay** as the only evaluable mode;
a timeout, a budget and a closed list of "no answer" reasons; the key never in a navigator's
environment. The contracts, the import-table rows, the perception process and the identity rule are
on [the gateway's page](ARM-MODELGATE.md), written to be lifted into an RFC.

**Timing.** B1 (the library) and B2 (the first experiment) do not wait for A9; B4 (the perception
process) and B5 (planning) do. The first experiment, its three tiers of frames and the facts about
the model, read on 2026-12-25, are on [the experiment page](ARM-GEMINI-EXPERIMENT.md).

**What it needs from the ADRs.** A new ADR "one model gateway, segmented by capability", and an
amendment to ADR-0028 so a remote model has an identity: only a replay run is evaluated, and what it
names is the hash of its sealed recording. The existing LLM planner in Mission Control
(`libs/missions`, `LlmPlanner`) already calls a model with its own key, records nothing and has no
budget, so the gateway is not "the only caller" until it is moved onto the gateway or exempted
(Q12).

**Who else uses it.** [The navigator v2 plan](NAVIGATOR-V2-PLAN.md), Track C, proposes Gemini for
the
LEGO robots. The robotics lab session agreed that the gateway is the one route and that there is one
joint ADR-0028 amendment. Its items become consumers, and they are its own to write once this plan
is on `main`: C1 is B2 on LEGO renders; C2 is a socket client plugin with the model call in the
perception process; C3 is `LlmPlanner` through the gateway, with a token scope that cannot run real
goals.

**Done when (Track B).** The experiment's table exists for ER 2 and for the open comparator, and a
replay of the recorded calls makes no call (a test with the network blocked).

## 4. Track C: cheap real arms

**Recommendation (Q15): two SO-101, a leader and a follower.** The design is open (Apache-2.0, with
URDF and MJCF), Menagerie carries its model, and LeRobot (Apache-2.0) drives it. The leader is both
the demonstration device for a later learned policy and, now, a physical way to pose the follower.

| Option | Price | Read from |
| --- | --- | --- |
| SO-101 leader and follower, parts, printed by you | $229.88 (US) | the open design repository's bill of materials, read 2026-12-25 ([SO-ARM100](https://github.com/TheRobotStudio/SO-ARM100)) |
| SO-101 follower only | $121.94 | the same |
| SO-101 assembled kit, both arms | about $220 to $299 | the research (retailers), not re-read |
| myCobot 280, later and optional | $499 to $759 | the research, not re-read |

An agent buys nothing. The order needs: the purchase, printing and assembly (or a kit), the supplies
(5 V for the 7.4 V servos; the repository's README says the 12 V servo variant needs 12 V and 5 A or
more), two USB-C cables, and permission to open serial ports on the X3 (not asked for here, to be
checked). **Phase 2:** on 2026-12-24 the operator chose a Workshop on each machine that has sensors;
the real arm plugs into the X3. The real arm's program speaks the servos' serial protocol through
the
`pyserial` the lidar driver already uses (approved 2026-12-20); LeRobot is heavier and its
calibration may write to the servos, which is a calibration session.

**Rules for a real arm.**

- AGENTS.md rule 6: no move, calibration or real-profile change without your go in the conversation.
- ADR-0027 decision 5: a goal on a real robot runs only after a passing simulator run of the same
  goal. ADR-0028 decision 6 refuses a remote model on a real robot, so a goal that needs one can
  never pass that rehearsal: a real arm's perception is local or absent.
- ADR-0024: one gate, a lease, STOP from any connection, always (Q10); software limits inside the
  model's joint ranges; speeds from the profile.

**Done when (Track C).** One scripted reach on the desk, with the operator present and STOP tried.

## 5. Track D: improvements to the rest of the lab

Detail, ties to the posts and effort are on [the improvements page](ARM-IMPROVEMENTS.md).

| Item | What it is | Needs | Sessions |
| --- | --- | --- | --- |
| D1 | Link and joint inspector with a pose readout for the existing robots | nothing (shares A4's code) | 1 |
| D2 | A drag gizmo to set a start pose in Mission Control | Q8 | 1 |
| D3 | A coverage map for the mobile robots (reachable area, sensor field of view) | nothing | 2 |
| D4 | "Not checked", derived from data, as a fifth footer word | Q16 | 1 |
| D5 | A robot-neutral replay check of a navigator's decisions | a check of what `navcore` has | 2 |
| D6 | Model pointing as an overlay in the Workshop's detections view | B2, B3 | in B3 |
| D7 | An arms lesson (forward kinematics, IK, workspace) with charts | Q16, A6 | 2 |

## 6. Order, risks and effort

**What starts now, without hardware.** S0 (on your go), A0, and then A1 to A9 in the table's order
as answers arrive; D1, D3, D4 and D5; B1 and B2 (on rendered frames, after Q11 to Q14). Hardware is
needed only for Track C and the real entry of A10. **Order against the computer vision session:**
start now on what it does not own, and stay out of `apps/workshop`, `libs/sensor` and
`libs/web/viewer` while it runs. A4, D1, D2 and D4 touch `libs/web/body`, `libs/web/provenance.js`
and the apps' body views, not the viewer; B3, D6 and D7 wait until it lands.

**Pull requests.** One pull request per repository per batch (AGENTS.md): the arm work is one
batch; steps are commits on one branch, pushed without a pull request, and one session assembles
the single request when you call the batch done.

**Effort.** About 26 to 39 sessions for A, B and C (the table above, plus B1 2 to 3, B2 1 to 2, B3 1
to 2, B4 1 to 2, B5 1 to 2, and Track C 2 to 3), and about 7 for Track D. **This is a guess**: no
velocity data backs it, review rounds are not in it, and it should be re-estimated after S0 and A3.

| Risk | Mitigation | Rollback |
| --- | --- | --- |
| The arm cannot grasp | S0 first, with a stop or go rule | delete the scratch folder; nothing was registered |
| ER 2 is a preview and its id may change or end | segments are model-neutral; replay keeps results; register another model | deregister the model; recorded runs still replay |
| The price doubles on 2027-01-01 (read 2026-12-25) | a cap per key; batch is half price | lower the key's cap or turn the key off |
| Profile or kind changes break the LEGO robots or the duck | changes are additive; before-and-after runs on all three (rule 5) | revert the arm branch's commit; the arm work is one branch |
| mink needs Python 3.11 and three packages | its own virtual environment; a fallback solver | remove `libs/armcore`'s dependency; no other project used it |
| The real arm on STOP falls or strikes | STOP holds position; operator present; simulator rehearsal first | cut the arm's power supply and unplug it |
| A collision with the computer vision session in `libs/web` | stay out of the viewer; list the touched files | drop the commit and rebase |
| The effort is a guess | re-estimate after S0 and A3; each step leaves the lab working | stop at any step |

## 7. Not verified

Only what could change a decision:

- That the SO-101 model can grasp at all (S0 answers it) and that its gripper force suits a 25 mm
  cube.
- That ER 2 is reachable through any OpenAI-compatible route or through LiteLLM: Google's robotics
  page documents only `/v1beta/interactions`, and no alias in the homelab's config serves an ER
  model (read 2026-12-25; the live model list needs a key and was not read). The paid tier's full
  data terms were not read.
- mink 1.5.0's requirements (Python 3.11, `mujoco >= 3.10.0`, `qpsolvers[daqp]`) were read from its
  repository's `pyproject.toml`, not installed or run here.
- Whether the STS3215 servos report load and temperature (it decides whether the joint anomalies of
  ADR-0016 work on the real arm) and what LeRobot's calibration writes to them.
- That the X3's serial ports are usable without a group or rule you would have to add.
- Whether an arm needs a site (it decides whether Q9's site guardrail question arises at all).
- That a headless MuJoCo render works on the X3 for the arm's camera.
- The kit and myCobot prices (search snippets in the research).
- The effort figures: guesses.

## 8. Sources

- **The ask, 2026-12-25:** "Make a plan for how to bring all of this in while we wait on the
  computer
  vision work": bring in arms (MuJoCo Menagerie); integrate Gemini Robotics-ER 2; get a few cheap
  arms; improve the other things with what was learned; have the robotics lab session review it.
  Then, on Track B: "a generic gateway and then segments per capability inside."
- **The code** was read at `main` `e52d3f54` on 2026-12-25. Docs: ADR-0022, ADR-0024, ADR-0027,
  ADR-0028, ADR-0031, ADR-0035, ADR-0040, ADR-0042; RFC-0021, RFC-0028, RFC-0042, RFC-0049,
  RFC-0050;
  `libs/runner/CONTRACT.md`. The research is [ARM-RESEARCH.md](ARM-RESEARCH.md); its corrections are
  in a table at its top.
- **Menagerie** (`google-deepmind/mujoco_menagerie`), the SO-ARM100 repository, mink, LeRobot and
  Google's pages were read with `gh` and `curl` on 2026-12-25; the homelab's LiteLLM from its
  repository, read-only.
- **Two documents disagree and one is stale.** `libs/runner/CONTRACT.md` says the part-merge
  hand-off
  is "not built" and ADR-0022's 2026-12-17 amendment is "Proposed". ADR-0022's own text records the
  amendment as accepted that day, and the merge (`TruthCopy.add_part`) is built with nothing yet
  handing it a recording. So the amendment stands and the contract's "Proposed" line is stale; it
  is to be corrected in the same batch as B1, since the gateway's call records use that path.
