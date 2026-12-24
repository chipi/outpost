# All the robots in one MuJoCo world: a spike, for later

**Status:** parked by the operator, 2026-12-24 ("document this spike for later"). Nothing is built.
What follows is from reading the code and the documents on 2026-12-24, not from a run.

## The question

The operator (2026-12-24): can the duck, the NXT and the EV3 run at the same time in one MuJoCo world,
seeing and bumping into each other?

## Today

- Each simulated robot has its own slot: its own simulator process, world and clock
  ([ADR-0040](../adr/ADR-0040-the-core-path.md) amendment 3). They share the scene's frame, not a
  physics world, and cannot see each other.
- The LEGO robots: each gate program builds its own `MjWorld` from one `robot.xml` and the scene
  (`libs/mujoco/src/outpost_mujoco/mj_world.py`, started by `libs/simhost/src/outpost_host/mujoco.py`).
  The world advances only on commands.
- The duck: Pollen's simulator (`duck-sim`, its body server and daemons), a MuJoCo world of its own
  (Pollen's MJCF, rewritten with the lab's boxes by `libs/simhost/src/outpost_host/duckworld.py`). It
  runs continuously at real time or above, because the walking policy must balance.
- No document decides several robots in one world: [RFC-0048](../rfc/RFC-0048-one-map-and-the-world-at-bring-up.md)
  lists it as not covered; [RFC-0036](../rfc/RFC-0036-multi-robot.md) is several robots in Mission
  Control; [RFC-0021](../rfc/RFC-0021-sim-host-and-payload.md) open question 3 (several ducks in one
  body server) is open.

## What it would take

1. **A world host:** one process that owns one model and one clock, and serves each robot's gate
   and truth port (one truth port per robot keeps `truth_connections` per robot as now). A new host
   kind or several robots per slot: an ADR-0040 amendment or an RFC.
2. **`MjWorld` for several robots:** each `robot.xml` attached with a name prefix (MuJoCo's
   `MjSpec.attach`); per-robot joint, actuator and sensor tables (`range_cm` reads every sensor in
   the model today); the robots' geoms set to collide with each other (today `contype 2,
   conaffinity 1`: two LEGO robots pass through each other).
3. **The duck in our world:** its model is MuJoCo already (the video export loads it), so the
   physics fits. The work is replacing Pollen's body server: our world steps the duck's model with
   its learned walker (ONNX on the CPU) at its control rate and answers the body server's socket
   protocol, so the duck's gate is unchanged. The protocol's size is not known. Pollen's model is
   CC-BY-NC-SA.
4. **One clock** for all: the LEGO robots move from stepping on commands to the duck's continuous,
   real-time stepping.
5. **Placement without a restart:** placing one robot today restarts its simulator; a shared world
   needs a per-robot reset, and the host service's unit of "up" changes (`service.py`'s `Job`).
6. **The checks:** the evaluator counts contact with the scene's boxes only; robot-to-robot contact
   is not counted. The navigator would see another robot only through its own sensors (rule 2), as
   an unmapped obstacle; the LEGO robots' single ultrasonic beam will not avoid a moving robot
   reliably.
7. **The Observatory:** one run per robot works unchanged; a replay that shows the other robots
   would need their poses in the run, which no contract has.

## The spike (about a day, off the core path)

1. Load the duck's model, the NXT's and the EV3's into one MuJoCo model in the apartment; check it
   builds and steps.
2. Walk the duck there with its own policy.
3. Check that the three collide and that the LEGO range sensors see the duck.

If the duck walks, the rest is the engineering above and an RFC; if not, the spike shows that
Pollen's body server cannot be replaced cheaply. The cheaper first cut, without the duck: the NXT
and the EV3 in one world (items 1, 2, 4 to 6), a test through the core path with two robots a metre
apart. Either way, rule 5 applies: `MjWorld` changes for every LEGO run.
