# RFC-0039: Sensor kits for the LEGO robots: one body, many sensor sets, the same in sim and on the floor

**Status:** Accepted by the operator, 2026-12-19, after the trim in the revision note below
(proposed 2026-12-08). The operator decided it is built after
[RFC-0038](RFC-0038-navigator-for-any-robot.md) step 10 (the NXT to a goal in MuJoCo with its
ultrasonic; built). The mount kits, the 8x8, the lidar, the iPhone, the deck and the hybrids on the
floor (steps 1, 2 and 5 to 8) are not built. **Decided 2026-12-08 (the operator, the recommended
option):** the first map source on the LEGO and Pi robots is the RPLIDAR C1 with SLAM Toolbox, the
Burger's path in MVP 2, built once for both; the 8x8 with mapd comes second (section 3, the note
after the steps).
**Date:** 2026-12-08, accepted 2026-12-19
**Builds on:** [RFC-0037](RFC-0037-lego-in-mujoco.md) (the LEGO robots in MuJoCo),
[RFC-0038](RFC-0038-navigator-for-any-robot.md) (the range interface, D2 and D5: the 8x8 and mapd
for the LEGO robots belong to the Pi module), [the Pi module plan](../wip/PI-MODULE-PLAN.md),
[sensors against ROS](../wip/SENSORS-VS-ROS.md).

**Revision note, 2026-12-09:** the Workshop ([RFC-0042](RFC-0042-the-workshop.md),
[RFC-0043](RFC-0043-sensor-profiles-and-units.md)) overlaps this RFC. The camera noise model and
the characterisation (steps 3 and 4, sections 2.3 and 2.6) are now the Workshop's stages 4 and 5
(live baseline, fitted); a camera's settings file (2.3) is the sensor page's `sim.<simulator>`
block. Steps 2 and 5 build their MuJoCo sensors (the 8x8 grid, the lidar fan) in `libs/sensorsim`.
The rest of this RFC stands.

**Revision note, 2026-12-19 (the trim before acceptance; the operator chose "accept after a trim"):**
what the Workshop already owns is cut and pointed to, so the two documents do not say one thing
twice. Cut:

- **Steps 3 and 4** (the characterisation session; the camera adapter with its two settings files).
  They are the Workshop's: stages 4 (live baseline) and 5 (fitted) of RFC-0042 section 3.4, and its
  adapters, section 3.6. The step numbers stay, so references hold.
- **Section 2.3** (the camera adapter, its settings file per camera and the OAK-D Lite and D435f
  noise descriptions): the messages a simulated sensor publishes are RFC-0042 section 3.6's, and the
  noise and dropouts are the sensor page's `sim.<simulator>` block (RFC-0043 section 3). Kept: the
  cameras' place in the sensor table and the virtual 8x8.
- **Section 2.6** (the characterisation session): RFC-0042's stages 4 and 5 and its live compare.
- **Section 2.1's "and the sensor's settings"**: a sensor's settings are the sensor page's; the kit
  places sensors.
- **Two open questions:** which messages the adapters publish (RFC-0042 section 3.6 fixes them: ROS
  `sensor_msgs` shapes per kind) and whether CI can render (the Workshop's `lab-bench` host check
  probes the renderer).

Kept: the decided lidar-first order (section 3, the note after the steps), the IMU, the iPhone, the
deck and the Jetson question.

**Revision note, 2026-12-25:** section 2.8 records the operator's augmentation kits (a Pi 5 with
the OAK-D Lite, the Jetson with the D435f, the iPhone), recorded and not designed. No decided text
changed.

## 1. Why

The LEGO robots are generic moving platforms that a Raspberry Pi 5 turns into hybrids (the
operator, 2026-12-08). The sensors for them are bought or on the way: a VL53L8CX 8x8 time of
flight, an RPLIDAR C1, an OAK-D Lite, an Intel RealSense D435f, an IMU, and the operator's
iPhone 15 Pro. Each sensor changes what a robot can do; which one is worth mounting is a question
the simulator can answer before anything is built, if a robot is its body plus a sensor set and
both run the same in MuJoCo and on the floor.

RFC-0038 D5 keeps the ultrasonic (`range1d@1`) first, so the range interface is not drawn around
the duck's 8x8 alone. This RFC is the second and third sensor shapes on that interface.

## 2. Proposal

### 2.1 A robot is a body and a mount kit

The body is what `robots/ldraw/from_ldraw.py` writes today (`robots/<robot>/robot.xml`). A mount
kit is a small file per sensor set that places sensors on the body: a site and its pose for each
sensor (an 8x8 here, a depth camera there, a lidar on top); a sensor's own settings are its page's
([RFC-0043](RFC-0043-sensor-profiles-and-units.md)). A body with
a kit is a robot file and a profile variant in Mission Control ("NXT + 8x8", "EV3 + OAK-D"). The
same challenge on each combination says what each sensor buys.

### 2.2 The sensors, in MuJoCo and in the navigator

| Sensor | In MuJoCo | Range plugin | Map |
| --- | --- | --- | --- |
| Ultrasonic (built) | one rangefinder fan | `range1d@1` (RFC-0038 step 9) | dead reckoning and remembered points |
| VL53L8CX 8x8 (bought) | 64 rangefinders in the sensor's grid at its pose | `tof8x8@1`, the duck's, unchanged | mapd, the duck's path |
| OAK-D Lite, D435f | MuJoCo's depth and colour rendering from a camera at the mount (the noise is the Workshop's: [RFC-0042](RFC-0042-the-workshop.md) section 3.6) | a virtual 8x8 (the depth image reduced to the 8x8 grid: `tof8x8@1` and mapd reused), or a scan from the image | mapd, or SLAM Toolbox |
| RPLIDAR C1 | a fan of rangefinders over 360 degrees | the 2D scan plugin (the Burger's, RFC-0025) | SLAM Toolbox |

### 2.3 The camera adapter (cut 2026-12-19: the Workshop's)

A simulated camera, its messages, its noise and its settings per camera are
[RFC-0042](RFC-0042-the-workshop.md) section 3.6 (writing a simulator adapter) and the sensor
page's `sim.<simulator>` block ([RFC-0043](RFC-0043-sensor-profiles-and-units.md)). What stays here:
MuJoCo's rendering needs OpenGL, and rendering is slower than rangefinder rays, so camera runs are
slower.

### 2.4 The IMU

mapd reads the trunk's orientation (`imu.quat`: the tilt places the 8x8's beams, the yaw is the
heading). The NXT has no IMU and the EV3's gyro has one axis. In MuJoCo an IMU is a sensor site.
On the hybrids: the Adafruit BNO085 (4754), chosen 2026-12-08 over the SparkFun LSM6DSV16X at the
same price because it arrives sooner and fuses on the chip. On the Pi it runs in UART-RVC mode
(the P0 jumper), because the BNO08x's I2C clock stretching is known to fail on Raspberry Pis
([Adafruit](https://learn.adafruit.com/raspberry-pi-i2c-clock-stretching-fixes?view=all)).
UART-RVC gives heading, pitch and roll; the quaternion is computed from them. It is mounted rigidly
near the centre between the wheels.

### 2.5 The iPhone 15 Pro: truth for real runs, and the apartment as a scene

- **Truth on the floor.** In MuJoCo every run has truth; on the apartment floor there is none, so
  the dead reckoning's error on hardware cannot be measured. ARKit's visual-inertial pose, with the
  phone fixed to the robot, recorded beside the robot's odometry, is a truth reference for real
  runs (RFC-0037 step 6, the calibration). About 187 g (not checked): the EV3 base, low on the
  chassis, not the tracked NXT. Getting the data off the phone needs a streaming or recording app
  (Record3D streams colour and depth to Python over USB or Wi-Fi; its current features and price
  are not checked).
- **Scope against the Workshop.** The iPhone as a bench's truth (`truth: iphone`) is RFC-0042's
  (section 3.5); the two bullets here are its use on a robot's run and the apartment scene.
- **The apartment as a MuJoCo scene.** A LiDAR scan of the rooms (a scanning app's OBJ or USDZ
  export) turned into a scene replaces the hand-made boxes, so sim runs happen in the real
  apartment. A first, free check: scan one room and look at the mesh's quality.

### 2.6 The characterisation session (cut 2026-12-19: the Workshop's)

Recording the cameras beside the lidar and fitting the noise are RFC-0042's stages 4 and 5
(section 3.4) and its live compare (section 3.5).

### 2.7 The mechanical side: a deck on top, and the phone

**A sensor deck.** One LEGO Technic deck per robot, pinned to the body at fixed points, carries
the Pi, the power bank and the sensors; it comes off with the pins, so the robot stays a LEGO
robot. Technic holes are on an 8 mm grid; the Pi 5's mounting holes (58 x 49 mm, M2.5) are not
(58 / 8 is 7.25), so the Pi needs an adapter between the two: a 3D-printed or laser-cut plate
with Technic pin holes on one side and the Pi's holes on the other, or, without a printer, a flat
plate with Technic pins glued in, or the Pi in its case strapped to a Technic frame. The
non-LEGO sensors take the same adapter: the BNO085 and the 8x8 breakouts on M2.5 standoffs, the
cameras on their 1/4-inch tripod thread, the lidar on its own holes.

**Where each part goes:**

| Part | Place | Why |
| --- | --- | --- |
| RPLIDAR C1 | the highest point, nothing around it | it scans a flat 360-degree plane; anything at its height is a blind sector |
| OAK-D Lite or D435f | the front, tilted down a little | it must see the floor ahead for drops as well as obstacles |
| VL53L8CX | the front, low, as on the duck | its 45-degree cone covers the floor just ahead |
| BNO085 (kits A, B) | near the centre between the wheels, screwed down | an IMU reads the frame it sits on: wobble is noise |
| Power bank | low and centred | it is the heaviest part |
| Pi 5 | where the cooler has air and the cables are short | the cooler blows up and out |

**Weight and balance.** The payload is heavy for a LEGO robot. Weights below are from memory and
not checked: a 20 000 mAh bank about 350 to 450 g, the lidar about 110 g, a camera 60 to 75 g, the
Pi with its cooler about 50 g, the phone about 187 g. A full deck can match the EV3 base's own
0.85 kg (an assumption itself). The model already shows the danger: braked hard, the bare EV3 base
pitches 20 degrees onto its nose (LEGO-V1 step 2). So the deck is modelled before it is built: in
MuJoCo each part is a body with its mass at its mount pose (the mount kit of 2.1 carries both), and
the sim says whether the robot tips on a brake, how much slower it accelerates, and where the
centre of mass must stay. A smaller bank (10 000 mAh) is the first answer if it tips.

**The iPhone.** A phone clamp with a 1/4-inch thread (or a cradle of Technic frames with rubber
pads) on the deck, low and at the front of the EV3 base, facing forward. Two rules: it is rigid to
the chassis, because ARKit's pose is truth for the robot only when the phone cannot move on it; and
the offset from the phone to the robot's base frame is measured once and kept with the kit (a pose
in the mount file), so its pose converts to the robot's. It must not block the lidar's plane or a
camera's view. The phone is not carried by the tracked NXT (narrow, top-heavy).

### 2.8 Augmentation kits (the operator, 2026-12-25)

**Recorded, not designed.** This section keeps the operator's plan of 2026-12-25. It will be
designed when the operator starts assembling. Nothing here is decided beyond what the operator said.

**Kits** for the LEGO robots and for any other robot body. Three, and the operator is open to other
pairings:

- **Kit A:** a Raspberry Pi 5 (8 GB) with the OAK-D Lite. The camera's on-board AI processor runs
  detection, so a Pi is enough.
- **Kit B:** the Jetson, with the Intel RealSense D435f, whose raw depth the Jetson's GPU handles.
  Section 5 records the Jetson as an Orin Nano Super developer kit; the operator called it "Jetson
  Nano Pro", so the model is to be confirmed.
- **Kit C:** the iPhone 15 Pro, placed on any robot (depth, LiDAR, IMU; section 2.5).

**Sensors on hand:** the RPLIDAR C1 and two IMUs (the BNO085 of 2.4; whether both are that model is
to be confirmed). A second lidar is to be bought, and the operator wants to learn something
different. The recommendation, unverified: a small 3D lidar, on kit B and the desk first, compared
on weight, power, price and drivers before buying. Candidates: the Livox Mid-360 (already looked at
in section 4) and the Unitree L2. The reason: it addresses the low box and thin legs that a single
scan plane misses (milestone A's findings). A second C1 or a small 2D lidar would teach less.

**Mounting:** on the top of the two LEGO base robots, in a Technic enclosure (the deck of 2.7).

**Power:** a battery per kit. The operator has one; its model is to be recorded. Each kit is to be
specced and measured with a USB power meter. Facts to verify:

- The Pi 5 wants 5 V and 5 A, and many power banks give 3 A, which limits the USB power left for
  the camera.
- The Jetson developer kit takes about 19 V and draws roughly 7 to 25 W by power mode, so it needs
  a 20 V USB-PD bank with a trigger cable, or a pack with a regulator.

**Wireless:** the kit joins the lab over Wi-Fi. The Pi 5 has Wi-Fi built in; the Jetson developer
kit's Wi-Fi card is to be verified. Reaching a robot's sockets on another computer is built
(PRD-004 FR3.7).

**Kit to brick:** a cable, proposed as USB. The EV3 on ev3dev gets a network over USB, and its gate
runs over it; the NXT's connector link is to be checked in `libs/legoconnect`. The kit runs the
robot's gate and sensors locally.

**Open questions:**

- Whether kits go on non-LEGO bodies (the duck, a future robot).
- One kit per body, or any kit on any body.
- The battery model.
- The second IMU's model.
- A 3D printer for the adapter plate (section 5 already asks).
- The second lidar.

## 3. Steps

1. Mount kits: the file, its loader, one kit per robot with today's ultrasonic (no behaviour
   change).
2. The 8x8 on the NXT in MuJoCo: the grid of rangefinders, `tof8x8@1` and an IMU site, mapd.
3. Cut 2026-12-19: the Workshop's stages 4 and 5 (RFC-0042 section 3.4).
4. Cut 2026-12-19: the Workshop's adapters (RFC-0042 section 3.6) and the sensor pages' `sim` blocks.
5. The lidar in MuJoCo and the scan plugin.
6. The iPhone: the truth recording on a real run, and an apartment scene from a scan.
7. The deck in MuJoCo (2.7): the payload's masses at their poses; the brake, tipping and
   acceleration checked; then the deck built in LEGO with its adapters.
8. The hybrids on the floor: each kit on the real robot, the same challenges as in sim.

**Order, amended 2026-12-08 (the operator):** step 5 (the lidar in MuJoCo, the scan plugin, SLAM
Toolbox as the map source) comes before step 2 (the 8x8 with mapd). It supersedes
[RFC-0025](RFC-0025-mvp1-to-mvp2.md) question 16's "depth, mapd" (2026-11-24) as to order only; both
sensors stay allowed, each by what feeds it ([RFC-0038](RFC-0038-navigator-for-any-robot.md) D10),
and the Pi module's buy order follows ([PI-MODULE-PLAN.md](../wip/PI-MODULE-PLAN.md)). The RPLIDAR
C1 was ordered 2026-12-08. The step numbers above are kept, so references to them hold.

## 4. Not in this RFC

The navigator's core (RFC-0038); learned controllers for the LEGO robots; object detection on the
OAK-D (the semantic map, RFC-0025 section 5); a third-party lidar beyond the C1 (the Hokuyo
UST-10LX and the Livox Mid-360 were looked at on 2026-12-08 and not bought); the real car
recordings the operator mentioned (a separate idea).

## 5. Open questions

- Whether the virtual 8x8 from a depth image is good enough for mapd, or the cameras need their
  own grid step.
- The Pi's adapter plate (2.7): printed, cut, or improvised, depending on whether the operator has
  a 3D printer or access to one.
- **The augmentation kits (2026-12-25):** the operator's plan, recorded in 2.8, with its own open
  questions.
- **The Jetson (added 2026-12-08):** the operator has a Jetson Orin Nano Super developer kit
  coming. Where it serves: (a) on the desk, as the camera host: the D435f sends raw depth to its
  host, which the Jetson's GPU handles easily and a Pi 5 only tightly; (b) Isaac ROS, which makes
  RFC-0025 question 28 a live choice; (c) on a robot, only one that carries it: the developer kit
  is several times a Pi 5's weight and power (not measured), which section 2.7's deck and tipping
  check were not sized for. Recommendation: the Pi stays the LEGO robots' compute; the Jetson
  starts at the desk as the cameras' host and the place to try Isaac ROS, and goes on a robot only
  after a weight and tipping check in MuJoCo (2.7). The operator decides.

## Revisions after acceptance

### Revision 2026-12-25: the augmented LEGO, in the simulator

**Status of this revision:** Accepted by the operator, 2026-12-25. Written by the computer vision
session, reviewed twice by the robotics lab session. The RFC above stays Accepted. The operator's
two
answers on acceptance: Q-L (the iPhone kit carries only the phone) and Q-M (a FAIL is recorded
only).
Points marked **agreed** were agreed with the robotics lab session on
2026-12-25 (its review of the first draft, `83305bfd`). Every mass, size and pose below is a guess
until measured: each says where it comes from, or is marked **assumed**.

**What it revises:** section 2.1 (a body with a kit), section 2.2's row for the OAK-D Lite and the
D435f, and section 2.8 (the kits), for the simulator only. Every other section stands.

**Why:** [RFC-0053](RFC-0053-the-model-gateway-runner-and-host-side.md) part 4 needs an image and
its
depth from a simulated camera. The operator's answer to its Q28: "LEGO will get my depth cameras
mounted later. For now they are as they are, so we will have vanilla LEGO and augmented LEGO;
approach it like that." The operator then decided (relayed by the robotics lab session,
2026-12-25):

1. An augmented robot is a **new version of an existing body**, with the kit mounted on top. For the
   simulator's model "anything will do": boxes of roughly the right size, with the mass at the mount
   pose (sections 2.1 and 2.7).
2. **Three kit variants per body**, each a separately registered robot: Pi 5 with the OAK-D Lite, a
   Jetson with the D435f, and the iPhone 15 Pro (section 2.8's kits A, B and C).
3. **Kits A and B also carry the RPLIDAR C1 and the BNO085**, mounted and modelled. **Kit C carries
   only the phone**, whose own IMU and LiDAR are its sensors (the operator's answer to Q-L).
4. **A MuJoCo tipping and acceleration check** decides which body can carry which kit; the variant
   stays registered whatever the result.
5. **`ev3-base-oak` is the first built**; the others are specified here and built later.

The camera's image method (`camera.image`, RFC-0053 4.3) is checked against the renderer in
[CAMERA-IMAGE-CHECK.md](../wip/CAMERA-IMAGE-CHECK.md). The renderer is
`libs/mujoco/src/outpost_mujoco/render.py`; it is on the `b2-vision` branch and **not on `main`**.

#### R1. The variants

**Naming:** `<body>-oak`, `<body>-d435`, `<body>-iphone`. The suffix is the camera's sensor-page id
for `oak` and `d435`; the phone's page id is `iphone15pro`, and the suffix is the operator's word.
The body is the registered robot's name. The table is the whole list: three bodies, three kits.

| Body (registered) | Kit A: Pi 5 and OAK-D Lite | Kit B: Jetson and D435f | Kit C: iPhone 15 Pro |
| --- | --- | --- | --- |
| `ev3-base` | `ev3-base-oak` (**first**) | `ev3-base-d435` | `ev3-base-iphone` |
| `nxt-shooterbot` | `nxt-shooterbot-oak` | `nxt-shooterbot-d435` | `nxt-shooterbot-iphone` |
| `ev3-track3r` | `ev3-track3r-oak` | `ev3-track3r-d435` | `ev3-track3r-iphone` |

**Not in the table, and why.** `ev3-spike3r` has a profile but no registration and no `robot.xml`
(only its `.mpd` and URDF): it gets variants when it is registered with a MuJoCo model. `bench-rig`
is a rig with `drive: none`, not a moving LEGO body. `ldraw` and `lego` are shared parts. The duck
is not LEGO (section 2.8 asks whether kits go on it).

**Vanilla LEGO** is the three bodies as registered: no camera, no lidar, no payload, no image
socket. Nothing in this revision changes a run of it (R9). **The result of the tipping check
(R7) is recorded per variant and never removes one**: section 2.7 says the tracked NXT should not
carry the phone, and `nxt-shooterbot-iphone` stays in the table so that the check can say so.

#### R2. The kit items: mass and size

A kit's simulated model is boxes. Every number is **assumed**. Masses come from section 2.7's own
figures ("from memory and not checked") where it has one; sizes are from memory of the products and
were not read from a datasheet in this repository. Both are to be replaced by a kitchen-scale
weighing
and a ruler when the kit is built.

| Item | Mass (kg) | Box x, y, z (m) | Source |
| --- | --- | --- | --- |
| Deck plate (Technic, section 2.7) | 0.10 | square, side `radius_m * 1.414` of the body's footprint, 0.01 thick | assumed; the side is the footprint circle's inscribed square (EV3 0.156, NXT 0.141, Track3r 0.243) |
| Power bank, 20 000 mAh | 0.40 | 0.15, 0.07, 0.03 | mass: 2.7 (350 to 450 g); size assumed |
| Pi 5 with cooler and case | 0.05 | 0.09, 0.065, 0.03 | mass: 2.7; size assumed |
| Jetson developer kit | 0.25 | 0.10, 0.08, 0.03 | assumed; 2.7 and section 5 say "several times a Pi 5's weight, not measured" |
| OAK-D Lite | 0.065 | 0.09, 0.03, 0.02 | mass: 2.7 (60 to 75 g); size assumed |
| D435f | 0.07 | 0.09, 0.03, 0.025 | mass: 2.7; size assumed |
| iPhone 15 Pro, upright, with clamp | 0.187 plus 0.05 | 0.147, 0.071, 0.008 (phone) | phone mass: 2.5 ("about 187 g, not checked"); clamp, sizes assumed |
| RPLIDAR C1 and its post (kits A, B) | 0.11 plus 0.03 | 0.056, 0.056, 0.041 (head) | head mass: 2.7 (about 110 g); post and size assumed |
| BNO085 breakout | 0.005 | 0.026, 0.018, 0.004 | assumed |

A kit's parts: **A** deck, bank, Pi 5, OAK-D Lite, C1 and post, BNO085 (0.76 kg). **B** deck, bank,
Jetson, D435f, C1 and post, BNO085 (0.965 kg). **C** deck, phone and clamp only (0.337 kg): no C1,
no BNO085, no bank and no computer; the phone's own battery, IMU and LiDAR are its (the bank's
absence is my reading of "carries only the phone", **assumed**). The bodies' own masses are
`mass_kg`
in their `robot.xml`, all marked assumed there: EV3 base 0.85, NXT 0.7, Track3r 1.0. **So kit A or B
is 0.76 to 0.97 kg on a body of 0.7 to 1.0 kg**, which section 2.7 predicted ("a full deck can match
the EV3 base's own 0.85 kg"). The brick, battery and wires of the real kit are not modelled.

**Built layout, `ev3-base-oak` (2026-12-26).** The parts above are laid out in `robots/ev3-base-
oak/profile.json` (`payload`) as one stack on the robot's axis with no two parts overlapping: the
bank across the deck at its rear edge, the Pi on the bank, the OAK at the front, the C1's post and
head at the deck's centre with the scan plane at 0.205 m (the Pi's top plus 0.02), and the
footprint heights 0.225 m. The table's sizes of the bank, the Pi and the OAK are turned a quarter
and the head is 0.040 high. It is laid out so the brake case passes (2026-12-26), after the first
layout rocked 21.6° onto its nose; the front-margin check in `test_kit_variants` was set after
that result. The first layout's own record is `robots/ev3-base-oak/payload-check-first-
layout.json`. The first layout's result is in R7.

#### R3. The mounts

**The frame.** The profile's `mount` is the sensor's frame in the body's base frame (REP-103: x
forward, y left, z up; roll, pitch, yaw about fixed axes). The base frame is the chassis body's,
whose
pose `MjWorld.pose()` returns (x, y, yaw; yaw 0 faces +x). `pitch_deg` is positive nose down.

**`z_m` is measured from the floor, and the host subtracts `stand_z_m` to place it** (agreed). That
is what `MjWorld._add_ultrasonic` does (`mj_world.py:106`: `us_height_m - stand_z`), and what every
consumer reads (`world.py:72`, `face.py`'s config, `range1d.py:54`, `:99`). The first draft had the
sign backwards. For the EV3 base (`stand_z_m` 0.0618), a camera at `z_m` 0.145 is at 0.0832 in the
chassis frame, as a site on the chassis body, so it follows the chassis's tilt. **The EV3 profile
has no `mount.z_m` for its ultrasonic** (the site's z is read from the model, in the chassis frame):
the two LEGO conventions differ today, and the floor is the one for the new blocks.

**The renderer's camera.** The renderer places a camera by a world position and a rotation whose
columns are x right, y down, z forward. From a mount with yaw `a` and pitch `b`, and the chassis's
own pose, the camera's axes are right `(0, -1, 0)`, down `(0, 0, -1)`, forward `(1, 0, 0)` in the
chassis frame, turned by `Ry(b)`, then `Rz(a)`, then the chassis's rotation. With a level chassis
this was run (2026-12-25, scratch, EV3 base world): the centre ray's floor point projected to pixel
(320.0, 240.0) at yaw 0 and at yaw 30 degrees. **With a tilted chassis it was not run**; the gate's
render must use the chassis's full orientation, not its yaw alone.

**Values, all assumed.** The rule, from section 2.7's words and the geometry in R2: parts sit on the
deck at `deck_top = footprint.height_m + 0.01`.

| Sensor | Rule | EV3 base | NXT | Track3r |
| --- | --- | --- | --- | --- |
| Depth camera (kits A, B) | front of the deck, 0.03 above its top face; `x_m` 0.08 (the EV3's ultrasonic is at 0.086); pitch 15 degrees down | z 0.145 | z 0.15 | z 0.137, `x_m` open (its front is not read) |
| RPLIDAR C1 (kits A, B) | on its post, **the highest point, with nothing at or above its scan plane**: plane at the tallest other part's top plus 0.02; `x_m` 0, `y_m` 0 | plane 0.175 | 0.18 | 0.167 |
| BNO085 | near the centre between the wheels, screwed down: `x_m` 0, `y_m` 0, `z_m` = `stand_z_m` + 0.01 | 0.072 | 0.062 | 0.056 |

Kits A and B's tallest part (bank, Pi or Jetson) tops at `deck_top + 0.03`, and plane height is that
plus 0.02 clearance, so `height_m + 0.06`. The C1's own plane height inside the unit is not known
(assumed at the head's mid-height, the head being 0.041 tall). **Kit C** has no C1 or IMU: its only
payload is the phone, upright at the front of the deck (`x_m` 0.08, assumed), 0.147 tall, so its
highest point is `deck_top + 0.147 = height_m + 0.157`.

**The body's size changes.** The camera, the C1 and the phone are above the body's
`footprint.height_m` and `overhead_clear_m` (EV3 0.115). Those two numbers mean a robot may pass
under
an obstacle whose underside is above them (`overhead_clear_m`), so **an augmented profile's
`footprint.height_m` and `overhead_clear_m` are the highest point's**: for kits A and B the plane
height plus 0.02 (assumed, half the head), for kit C the phone's top. EV3 base: 0.195 (A, B), 0.272
(C); NXT 0.20, 0.277; Track3r 0.187, 0.264. Left at the body's value, a planner would drive the
robot
under a table it would hit.

#### R4. The profile keys

**One place for every value** (rule 1; RFC-0044's one value for sim and real). A kit variant is its
own registered robot (**agreed**, Q-C): its `profile.json` is the body's with its `id` and `label`,
the kit's sensor blocks, the `payload` block and the two footprint heights changed, and the values
sit
in the **base profile**, not in `variants.sim`. Its registration lists `mujoco` only, with no `real`
entry until the kit is mounted and measured (**agreed**). The "mount file" of section 2.1 is that
block of the profile: a second file with values would break rule 1.

I checked on a copy of the EV3 base's profile that `runfile.profile.load_profile(path, "sim")`
accepts a `depth_image` block with the numbers below (2026-12-25, scratch): each number needs a
provenance entry, and the block needs `measured` and `why`. Fields it **refused**: `impairment`
(`unknown fields ['impairment']`) and `kit`. A `payload` block is not in the schema either (not
tried, none exists: `profile.py:301` has `body` with three keys and nothing for parts).

| Block and key | Value | Provenance | Source and `measured` note |
| --- | --- | --- | --- |
| `sensors.depth_camera.kind` | `depth_image` | chosen | the existing kind |
| `.sensor` | `oak` (kit A), `d435` (kit B) | chosen | the sensor page's id: facts only. **In a simulated entry it never selects a device** (`reader.py` module text: a simulated entry never gets a real reader) |
| `.source` | `image` | chosen | the host's socket name (agreed) |
| `.frame` | `depth_camera` | chosen | the message's frame id |
| `.width_px`, `.height_px` | 640, 480 (kit A); 640, 360 (kit B) | assumed | MuJoCo's default buffer is 640x480; the OAK's colour is 4:3, the D435f's 16:9; the D435f's minimum-depth fact is at 640x480; under the gateway's 1,024 px. Neither device's depth mode checked |
| `.hfov_deg` | 69.0 | datasheet | `colour_hfov_deg` of both sensor pages. The datasheet's field is for the full sensor; an ISP crop at this size may change it, not checked |
| `.encoding` | `uint16-mm` | chosen | RFC-0053 4.3's proposal |
| `.range_min_m` | 0.8 (kit A), 0.175 (kit B) | datasheet | kit A: the OAK's `stereo_ideal_range_m` [0.8, 12] and its 800P `min_z_m`; **the ideal range wins over the 0.2 and 0.4 m modes, which need extended disparity**. Kit B: `min_z_640x480_m`. The face zeroes depth below it |
| `.range_m` | 4.0 | chosen | the OAK's stated accuracy ends at 4 m; the duck's `tof8x8.range_m` is 4.0 |
| `.mount.x_m`, `y_m`, `z_m`, `pitch_deg`, `yaw_deg`, `roll_deg` | R3's table; `y_m` 0, yaw 0, roll 0 | assumed | R3. None measured |
| `sensors.lidar` (kind `scan2d`, `sensor` `lidar`) | `range_m` 12, `range_min_m` 0.05, `samples` 500, `angle_min_deg` -180, `angle_max_deg` 180, `angle_increment_deg` 0.72 | datasheet | `range_max_m` 12 m, `blind_range_m` 0.05 m, `angular_resolution_deg` 0.72 of the lidar page. 500 is 360 / 0.72. The page's accuracy (30 mm) is a noise and is **not** in this block: no noise yet |
| `sensors.lidar.mount` | R3's table | assumed | R3 |
| `sensors.imu` (kind `imu`, `sensor` `imu`) | `orientation` true | chosen | the BNO085's rotation vector (the page's `rotation_vector_max_rate_hz` 400) |
| `sensors.imu.mount` | R3's table | assumed | R3 |
| `payload.<item>` (new block) | `size_m` [x, y, z], `mass_kg`, `pos_m` [x, y, z] (z from the floor) | assumed | R2. Each item has its own `provenance` and `measured` |
| `footprint.height_m`, `overhead_clear_m` | R3 | assumed | R3 |

**What is not a value here.** There is **no `rate_hz`** on any of the three sensors: the camera's
render happens at the call, and nothing reads a rate (the lidar's 10 Hz and the IMU's 400 Hz are
datasheet facts for whoever reads them). RFC-0053 3.2's perception keys (the labels, the model
alias,
`period_s`, the perception range) are **RFC-0053's**; `profile.py` has no `perception` interface,
and
this revision adds none.

**What is derived, and by one function.** The vertical field of view and the intrinsics are
derived from `hfov_deg`, `width_px` and `height_px`: `fovy = 2 * atan(tan(hfov / 2) * height /
width)`
(69 degrees at 640x480 gives 54.54), `fx = fy = (height / 2) / tan(fovy / 2)`, `cx = width / 2`,
`cy = height / 2`. **One function in `runfile` computes them** (proposed name
`runfile.depthcamera.intrinsics(block)`; standard library only), and the gate's render, the
perception process and the render test all call it. No other place does the arithmetic.

**Impairment.** The renderer's depth is clean. RFC-0053 Q23 was answered "yes, impaired, and the
frame
says so". **The first build is clean anyway: that overrides Q23's answer, which only the operator
can
change** (the robotics lab session is asking). Until the operator amends Q23, every `camera.image`
answer and every call record carries `impairment: {applied: false, preset: null}`. When a noise is
added
its number is the sensor page's `sim.mujoco.depth_noise_px` (null, "not fitted" today), and the
profile adds an `impairment` field to the `depth_image` kind, a change to `runfile.profile` (Q-F).

#### R5. The host-side wiring

- **An `image` socket only, for a robot whose profile declares a `depth_image` sensor.** Not a
  `camera` socket. A host with no `camera` socket gives `navapi.py:370` `None`, so no `--camera` is
  passed to the navigator and nothing changes there (**agreed**; a `camera` socket would make every
  goal fail, because `navapi.py:375` and `:402` pass the socket as `--camera` and the generic
  navigator refuses it, `generic_payload.py:96`, `:99-100`). From RFC-0053 part 3 on, the navigator
  is also handed `--perception`; that is not built.
- **`camera.detect` and seam 7 are not served for the augmented LEGO** (**agreed**, Q-I). This also
  avoids `SimCamera`, which cannot be built for a LEGO robot: it calls `robots.sim_dir()`
  (`sim_camera.py:49`), which exits for a robot registered with no simulator files
  (`robots.py:80-83`), and its `DEFAULTS` (`hfov_deg` 60) are constants in code. The image face
  never
  constructs a `SimCamera`.
- **The image face is its own program and its own start.** `outpost-runner face` cannot serve it: it
  exits for a host with no camera socket (`runner/face.py:32-35`) and builds a `CameraServer`. This
  revision recommends **a new subcommand, `outpost-runner image-face`**, started by a second class
  in
  `outpost_host` beside `Face`, with its own pid file and log (so `Face.stop` and `adopt`, which
  identify the program by name, never touch it). It serves the image socket from the gate's render
  and never reads the profile's `sensors.camera`. A new mode of the existing program was the
  alternative: rejected because the two differ in socket, holder and the class they build.
- **How it starts.** Today `outpost_host.face` starts `outpost-runner face` when the entry is not
  `real` and `names_a_driver(job)` is true (`face.py:62`), and reads the `camera` socket
  (`_socket_of`, `face.py:45`). **That condition stays as it is**, or the duck's face stops
  starting.
  The image face has an added, separate condition: **the entry's environment is not `real`, the
  profile declares a sensor of kind `depth_image` with `source: "image"`, and the host has an image
  socket and a truth.** (`names_a_driver` cannot be the image face's condition: `oak` and `rplidar`
  are both drivers, so it is true for any kit variant, and `_socket_of` then finds no camera
  socket.)
  `sensor: "oak"` is a page id for facts; it never selects a device in a simulated entry
  (`reader.py`'s module text: a simulated entry never gets a real reader).
- **Readiness.** `_hello` (`face.py:33`) opens a socket, sends `hello` and compares `contract` with
  `CAMERA_CONTRACT`. For the image socket it is the same call on the image path; it differs in the
  socket and in the answer's `methods: ["camera.image"]`. After RFC-0053 Q14's bump both seams
  answer
  the one constant, 2.
- **Where the socket's path is kept.** The image face's path goes in the `/environments` row under
  **its own key, `image`** (`{socket}`), never in `face`: `navapi.py` reads `face` as the camera
  socket (`hostsession.face_of`, and `served_by_service`, `navapi.py:880-935`), so a path there
  would
  be handed to the navigator as `--camera`.
- **The `mujoco` kind** gains `image` in `socket_of` (`mujoco.py:147-150`), `kinds.py`'s `socket`,
  and `host.py`'s `SOCKETS`, and the row and `up.json`. A vanilla robot's host answers `None`.
- **The render is in the gate program, on its truth protocol** (**agreed**, Q-D; RFC-0053 4.2 says
  "in the face's process", 4.4 says the gate program, and this follows 4.4). It returns **RGB and
  depth only**: the segmentation image is for tests, and no overlay is drawn. Two conditions:
  - **One thread owns the GL context, or the context is made current per call.** The truth server is
    a `ThreadingHTTPServer` (`ev3_sim.py:71`; the NXT's `web.py:601`), so a request runs in a thread
    of its own, and a MuJoCo renderer's context belongs to the thread that made it. **Not run.**
  - **The render takes the gate's lock and advances the world first**, as `sim_truth` does
    (`ev3_sim_mujoco.py:65` the `RLock`; `sim_truth` at `:136-140`, `_advance()` at `:139`): so the
    pose and the image are one instant, and `captured_at_ns` is stamped inside it. The NXT's gate
    was not read for its lock.
- **The offscreen buffer** is set in the model from `width_px` and `height_px`
  (`spec.visual.global_.offwidth`, `offheight`); `MjWorld` sets neither, and a render over 640x480
  raises today.
- **The payload** is read from the profile into `WorldParams` like the `us_*` values
  (`WorldParams.from_profile`, `ev3_sim.py:94`), and `MjWorld` adds each item as a box with its mass
  on the chassis body through `MjSpec`, as `_add_ultrasonic` adds the rays; the IMU is a sensor site
  on the chassis (section 2.4) and the C1 a fan of 500 rangefinder rays in a horizontal plane at its
  mount (section 2.2). **Not built.**
- **Where the body's model comes from: no host file exists, and a missing model is silent.**
  `drivers.py:182-183` takes `robot.xml` from the registration's own folder when it has one; with
  none, `host.py:289` falls back to `robots/ev3-base/robot.xml` **for any `ev3-gate` robot**. A
  Track3r kit variant with no `robot.xml` would therefore run the EV3 base's body without a word.
  So **every variant of a body other than `ev3-base` has its own `robot.xml` in its folder, a
  symlink
  to the body's** (and `ev3-base-oak` has one too, so the default is never the answer). The NXT's
  program is `nxt-web`, which the host gives no model (`host.py:289`), so its variants use the
  program's own body (`MjWorld`'s `DEFAULT_ROBOT`, **not verified** for the program). **The host
  resolves the path before it hands it to MuJoCo** (`Path.resolve()`
  where `drivers.py:183` writes `d["model"]`): `is_file()` at `:182` follows a symlink, but MuJoCo
  reads `meshes/...` relative to the directory of the path it is given, and the meshes are built
  only
  in the body's folder. A test (R9) checks that the model the host resolves is the body the profile
  names, and loads it.
- **`camera.image` on a robot with no kit.** There is no image socket, so nothing is asked. A face
  started without a render answers `{status: "unavailable", reason: "no_camera"}`.

**Kit C (the phone) has no simulated camera in this revision** (**agreed**, Q-J deferred): its
variants carry the phone as mass and a mount, and no `depth_camera`, `lidar` or `imu` block (the
phone's own sensors are not simulated). They
have no image socket, so no perception.

**Making the core path generic over a new EV3 robot** (**agreed**, the Track3r's precedent). Today
`make test-core-path` picks `sim_ev3.py` only for `ev3-base` and `ev3-track3r` (`Makefile:523`) and
passes `--robot` only for the Track3r (`:526`); `scripts/test_nightly.py` (`:57`, `:63`, `:71`) and
`scripts/test_deploy.py` (`:146`, `:162`) list robots by name; and the registration needs a
`robot.json` whose `backend` is `ev3-gate` (`drivers.py:152-160`). Each of those takes the new
variant by a rule (a robot whose `robot.json` backend is `ev3-gate`), not by one more name.

#### R6. What the navigator does with the lidar and the IMU

**Not decided.** The kits carry them and the simulator models them. Whether the navigator reads the
C1 (section 3's lidar-first order) or the IMU is a separate decision, and no navigator in this
revision does. The perception use that follows (RFC-0053 part 7) also needs the scene's objects to
have a colour and an identity ("the red cube"), not grey boxes; that is the scene's work, not this
revision's.

#### R7. The tipping and acceleration check

**Purpose:** say, in MuJoCo, which body can carry which kit. A failing variant stays registered; the
result is recorded and nothing else follows from a FAIL (Q-M, answered).

**It is a scenario on the core path, not a script of its own.** A test that builds its own `MjWorld`
assembles its own stack, which AGENTS.md calls a gap in the core path. The gate already takes the
hard
commands (drive and brake under the lease and the deadman, `ev3_sim_mujoco.py`), and the EV3 suite's
`sim_ev3.py` already drives a robot as a client does (`hold(sess, vx, vyaw, seconds)`,
`SCENARIOS = start, drive, wall, deadman, reset`). The check is **a new scenario, `payload`**, in
`sim_ev3.py` (and in `sim_nxt.py` for the NXT variants), run by `make test-core-path ROBOT=<variant>
ENV=mujoco`, which writes `robots/<variant>/payload-check.json` **the way `verify_write.py` writes
the
verified record** (beside the registration, or under `VERIFY_OUT`; only when the run passed its
stages; a checkout with other uncommitted changes refuses).

**What the gate lacks:** `sim_truth` gives pose and height only (`ev3_sim_mujoco.py:136-140`). The
scenario needs **a new token-gated truth read, beside the render's, that returns the chassis's pitch
and roll and which drive elements touch the floor** (under the same lock, after `_advance()`), on
the
truth port and not on the robot's gate port (ADR-0040 decision 8: a simulator-only method on a gate
port is a hole in the truth rule).

**The profile has no acceleration.** `locomotion` holds `cruise_mps` and `yaw_max_rad_s` for the
three bodies (EV3 0.497 and 4.2, NXT 0.3 and 1.85, Track3r 0.39 and 1.7) and no acceleration or
brake limit. So the cases drive at the profile's own limits, as a client would:

| Case | Command (the scenario's `hold`) | Length |
| --- | --- | --- |
| start | `vx` = `cruise_mps`, `vyaw` 0, from rest | 2 s |
| stop | the same until steady, then the always-accepted STOP | 1 s after |
| pivot | `vx` 0, `vyaw` = `yaw_max_rad_s`, from rest | 2 s |
| arc | `vx` = `cruise_mps`, `vyaw` = half of `yaw_max_rad_s`, from rest | 3 s |

**What is read:** the chassis's pitch and roll, and the floor contact of each drive element, at
every
sample; before the cases, the combined centre of mass and the tilt at which it passes over the front
contact line and over a side line (`atan(distance / height)`). **The drive elements are named by the
rule `MjWorld` itself uses for a side's row** (`_rows`: a joint or actuator called `left` or
`right`,
or beginning `left_` or `right_`; `rotor` is not one): on the EV3 base the two drive wheels, on the
Track3r the sprockets, idlers and road wheels of its two tracks (`left_wheel`, `left_idler`,
`left_w1` and so on), and the NXT's likewise. Which of their geoms carry collision was not read.

**Thresholds (all chosen, the operator's to change):**

- **FAIL:** a peak pitch or roll of 30 degrees or more, or any drive element off the floor for 0.1 s
  or more.
- **MARGINAL:** no fail, and a peak tilt more than 5 degrees above the **vanilla body's peak in the
  same case**.
- **PASS:** otherwise.

**The vanilla baseline gates the verdict, and so does the model.** The bare EV3 base pitches about
20
degrees onto its nose when braked hard (section 2.7, from LEGO-V1, not repeated here): 30 degrees is
10 degrees above that, so without the vanilla run a FAIL may be the model's brake and not the kit.
So
each variant's record carries the vanilla body's peaks from the same scenario on the same commit,
and
**a result is `inconclusive`, not PASS or FAIL, until three things are shown to survive the added
mass:**

1. **Speed:** the steady speed in the `drive` scenario against `cruise_mps`, within the tolerance
   that scenario already uses for the vanilla body (not read).
2. **Tacho:** the tacho against the truth's distance, within the vanilla body's own error in the
   same scenario.
3. **Stand height:** the chassis's resting height (the truth's `z`) against the vanilla body's, so a
   payload that sank the chassis into its floor contacts shows.

All three are read from the same runs by the same truth read. A variant that fails one is
`inconclusive`, and its record says which.

**What is recorded** in `payload-check.json`: the variant, the body's and the kit's mass, the
combined
centre of mass, the static angles, each case's peak pitch and roll with the time of the peak, each
case's longest lift-off, the vanilla body's peaks, the three survival checks, the result and the
margin to each threshold, the profile's sha256, MuJoCo's version and the commit. **Not run.**
Whether `MjWorld`'s motor model gives a faithful start and stop at 1.7 kg is unknown.

**Built (2026-12-26).** The scenario is `sim_ev3.py --only payload` (opt-in, in no default list),
run as `make test-core-path ROBOT=ev3-base-oak ENV=mujoco ARGS="--only payload"` and by the
nightly, which writes its record to the night's folder and never into the checkout; the rules and
the record are `runfile.payloadcheck`. A kit variant's record is `robots/<variant>/payload-
check.json`. **The first layout of `ev3-base-oak`** (commit ff4a8d9b, run 2026-12-26 early
morning) gave MARGINAL, not FAIL: peak pitch 21.6° on the start and stop cases against the vanilla
body's -1.6°, longest lift-off 0.066 s (left), and the speed, the tacho and the rest height
survived. Its record was not kept, and a rerun refused to write one because its pivot case moved
0.01 m, which the scenario's data check refuses. The layout was changed after that result: the
front tipping margin was 7° against the base's 9°, and the brake's own deceleration is about 0.13
g.

#### R8. Order of build

1. `outpost_mujoco.render` lands on `main` (the computer vision session).
2. `runfile`: the `payload` block, the one intrinsics function, and (if Q-F is yes) `impairment`.
3. `MjWorld` adds the payload, and for kits A and B the C1's rays and the IMU's site; the gate's new
   posture read; the
   `payload` scenario runs (R7) for `ev3-base-oak` and the vanilla baselines.
4. **`ev3-base-oak` registered**: its folder, `robot.json` with `backend: ev3-gate`, its own
   `robot.xml` (a symlink), a profile that passes the drift test (R9), `mujoco` only; the core path
   made generic (R5).
5. The gate's render on its truth protocol; the host's `image` socket and `outpost-runner
   image-face`
   with its `image` row key; the face's image method **in the same commit as RFC-0053 Q14's contract
   bump** (4.6).
6. The other eight variants, later, each with its own check.

#### R9. What a vanilla LEGO robot keeps, and the tests

No `depth_camera`, `lidar`, `imu` or `payload` block, no image socket, no face started for it
(`outpost-runner face` exits for a host with no camera socket, `runner/face.py:32-35`), no
perception
process
started for it, and its profile bytes are unchanged. Rule 5 in the cheap form: the vanilla core-path
runs (`make test-core-path ROBOT=nxt-shooterbot ENV=mujoco` and `ROBOT=ev3-base`) report the same
before and after.

1. **The render-to-projection check** (`libs/mujoco/tests`, beside the renderer's own test on
   `b2-vision`): an augmented world, the robot at a known pose with a non-zero yaw **and a tilted
   chassis**, a **small sphere** at a known world point (a box's centroid is not its centre's
   projection off-axis, so a sphere or one front-face point, not a box's centre); build the camera
   from the profile's block through the one intrinsics function; assert the sphere's projected
   centre lands within 1 pixel of its segmentation centroid and the depth there, after the
   `uint16-mm` conversion, is within 2 mm of the projected z. Run at pitch 0 and 15 degrees and two
   yaws, so a swapped sign fails. The floor version was run by hand (R3); this one was not.
2. **The profile chain:** the answer's `intrinsics` equal the renderer's `Camera` properties from
   the profile's `hfov_deg` and size.
3. **A robot with no kit:** the vanilla profiles load with none of the blocks;
   `outpost_host.socket(host,
   "image")` is `None` for each vanilla host; a face with no render answers `camera.image` with
   `{status: "unavailable", reason: "no_camera"}`; the perception process refuses it.
4. **The drift test, for all nine variants:** the variant's profile equals its body's except the
   `id`, the `label`, the kit's sensor blocks, the `payload` block, `footprint.height_m`,
   `overhead_clear_m` and their provenance entries, and the variant's `robot.xml` is the body's
   (a symlink to it). A body's later change then fails the variant's test instead of leaving it
   behind.
5. **The model test:** for each variant, the model path the host resolves (`up.json`'s `model`, or
   the program's own for the NXT) is the body the profile's `body.urdf` and `id` name, not
   `host.py:289`'s default, **and the model loads through the host** (the path handed on,
   `MjSpec.from_file` then compile, meshes found). It needs the built meshes, so it names `make
   ldraw-fetch build-robot ROBOT=lego` when they are absent.
6. **The `payload` scenario (R7)** and **rule 5**: the vanilla core-path runs before and after.

#### R10. Open questions

Agreed with the robotics lab session on 2026-12-25, subject to the operator's acceptance:

- **Q-A. Which camera and kit. Answered by the operator** (the three kits): the OAK-D Lite is kit
  A's
  and the D435f kit B's; the geometry is the same (69 degrees), so a kit changes `sensor`,
  `range_min_m` and the image's aspect.
- **Q-B. Which robot first. Answered:** `ev3-base-oak`; the others are specified and built later.
- **Q-C. How a body with a kit is registered. Answered by the operator:** a separately registered
  robot, `<body>-<kit>`, with the values in the base profile, `mujoco` only, a `robot.json`, and the
  body shared through
  `host.py:289`'s default (R4, R5).
- **Q-D. Where the render runs: the gate program**, on the conditions of R5.
- **Q-E. One pinhole for colour and depth:** yes for the first build; the depth's field of view is
  the colour's (69), not the stereo pair's (73 or 75).
- **Q-G. The mount's `z_m`: the floor, with `stand_z_m` subtracted** (R3).
- **Q-H. The kit's mass:** modelled now (R2), assumed.
- **Q-I. `camera.detect` for an augmented LEGO:** not served, and no `--camera` (R5).
- **Q-J. The phone's camera: deferred** (R5).

Still open:

- **Q-F. Where the depth noise lives, and Q23.** Clean in the first build, which needs the operator
  to
  amend RFC-0053 Q23 (R4).
- **Q-K. The `payload` block's schema.** Its keys and where it sits in `runfile.profile` are a
  change
  to the profile's schema (additive; not tried). Recommended: as R4 says.
- **Q-L. The iPhone kit. Answered by the operator, 2026-12-25:** it carries only the phone, whose
  own IMU and LiDAR are its sensors; no C1, no BNO085 (R2).
- **Q-M. What a FAIL does. Answered by the operator, 2026-12-25:** it is recorded only
  (`payload-check.json`); the variant stays registered.
- **Q-N. Whether the navigator uses the lidar and the IMU** (R6): not decided.

#### R11. Not verified

- Every mass, size, mount and `range_m`; the size 640x480 and 640x360 against either device's depth
  modes; the field of view at those sizes against the full-sensor datasheet figure.
- The renderer on a gate program's world, on a tilted chassis, with boxes, and on any LEGO body but
  the EV3 base (an empty 6 m square world, MuJoCo 3.10.0, EGL, 2026-12-25).
- That a mounted payload leaves `MjWorld`'s speed, tacho and stand-height calibration intact; the
  tipping check itself; the vanilla body's 20 degree peak (from LEGO-V1, not repeated).
- That one GL context can serve a `ThreadingHTTPServer`'s threads; the NXT gate's lock.
- That the resolved path of a symlinked `robot.xml` finds the meshes (the decision above; not run).
- A 1 to 2 MB answer on the image socket.
- RFC-0053 4.3's keys are proposals; this revision stands or changes with
  [the check](../wip/CAMERA-IMAGE-CHECK.md).
