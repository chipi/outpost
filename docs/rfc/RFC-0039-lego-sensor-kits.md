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
| BNO085 | near the centre between the wheels, screwed down | an IMU reads the frame it sits on: wobble is noise |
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

### Revision 2026-12-25: the augmented LEGO's simulated camera

**Status of this revision:** Proposed. Written by the computer vision session, for review by the
robotics lab session. The RFC above stays Accepted; nothing in this revision is the operator's
decision until the operator says so, and every value marked assumed is a starting point, not a
measurement.

**What it revises:** section 2.1's mount kit and section 2.2's row for the OAK-D Lite and the
D435f, for the simulator only. Every other section stands.

**Why:** [RFC-0053](RFC-0053-the-model-gateway-runner-and-host-side.md) part 4 puts a model beside a
navigator and needs an image and its depth from a simulated camera. The operator's answer to its
Q28 (2026-12-25): "LEGO will get my depth cameras mounted later. For now they are as they are, so we
will have vanilla LEGO and augmented LEGO; approach it like that." RFC-0053 4.4 left the design of
the augmented LEGO's camera to a named revision of this RFC, and this is it. Its image method
(`camera.image`, 4.3) is checked against the renderer in
[CAMERA-IMAGE-CHECK.md](../wip/CAMERA-IMAGE-CHECK.md); the renderer is
`libs/mujoco/src/outpost_mujoco/render.py`, which is on the `b2-vision` branch and **not yet on
`main`**.

#### R1. The two kinds of LEGO robot

- **Vanilla LEGO** is today's body with no camera: `nxt-shooterbot`, `ev3-base`, `ev3-track3r` as
  registered. Its profile has no depth camera, its host has no image socket, and nothing in this
  revision changes a run of it (R6).
- **Augmented LEGO** is a vanilla body plus one depth-camera kit, in the simulator only. It is the
  only
  LEGO robot that has `camera.image`, and so the only one a perception process may serve.

#### R2. The kit's camera

Which real camera the simulated one stands for is **Q-A below**. The two candidates, from the
sensor pages (`sensors/oak/sensor.json`, `sensors/d435/sensor.json`; each fact has its source and
read date there):

| Fact | OAK-D Lite (`oak`) | D435f (`d435`) |
| --- | --- | --- |
| Colour field of view, horizontal / vertical | 69 / 54 degrees (4:3 sensor) | 69 / 42 degrees (16:9) |
| Depth field of view, horizontal | 73 degrees (the mono pair) | 75 degrees at 640x480, vertical 62 |
| Stereo baseline | 0.075 m | 0.05 m |
| Minimum depth | 0.2, 0.4 or 0.8 m by mode | 0.175 m at 640x480 |
| Stated depth accuracy | below 2 percent below 4 m | none read |
| Far limit | ideal range 0.8 to 12 m | none stated |

**The geometry is the same for the two on the colour side (69 degrees horizontal)**, so the choice
changes the minimum range, the far range, the noise and the image's aspect (4:3 against 16:9), not
the pinhole's focal length at a given width. **The simulated kit has one pinhole**: the renderer
makes
the colour image and the depth from one `Camera`, so the depth is pixel-aligned with the colour and
has
the colour camera's field of view. A real stereo depth has its own (73 or 75 degrees) unless the
device
aligns it; the revision takes the colour camera's and says so (Q-E).

**Resolution and rate.** 640x480, assumed. Reasons that are in the repository: it is MuJoCo's
default
offscreen buffer (a larger render needs the model to say so, CAMERA-IMAGE-CHECK section 2), it is
4:3
as the OAK's colour sensor is, the D435f's minimum-depth fact is given at 640x480, and it is under
RFC-0052's 1,024 px. Neither device's own depth mode was checked against it. **Rate:** `rate_hz` 10,
assumed: the render took 9.5 to 14.2 ms at 640x480 on the machine it was tried on, and the slow
loop's
period is set by the model call (RFC-0052's example call took 1,840 ms), not by the camera.

#### R3. The mount on each robot

**The frame.** The profile's `mount` is the sensor's frame in the body's base frame (REP-103: x
forward, y left, z up; roll, pitch and yaw about fixed axes; `profile.py` comment above
`SENSOR_KINDS`). The base frame is the chassis body's, whose pose `MjWorld.pose()` returns (x, y,
yaw;
yaw 0 faces +x). `pitch_deg` is positive nose down. **`z_m` is measured from the floor**, as the
NXT's
ultrasonic is (`mount.z_m` 0.08 is `us_height_m` above the floor) and as the face's own camera
config
is (`libs/sensor/src/outpost_sensor/face.py`: "z up from the floor"); the host adds the chassis's
resting height (`stand_z_m`, `MjWorld._stand_z`) to place it (Q-G).

**The camera's orientation for the renderer.** The renderer's camera is x right, y down, z forward
in
the world frame (`render.py`). For a mount yaw `a` and pitch `b`, the camera's axes in the robot
frame
are right `(0, -1, 0)`, down `(0, 0, -1)` and forward `(1, 0, 0)`, turned by `Ry(b)` and then
`Rz(a)`
(and the robot's own yaw). This was run on 2026-12-25 for the EV3 base at the pose below with yaw 0
and 30 degrees: the point where the centre ray meets the floor, `z / tan(pitch)` ahead of the mount,
projected to pixel (320.0, 240.0) both times.

**Values, all assumed (none measured; the real kit is not mounted).** The rule: at the front, tilted
down a little (section 2.7's own words), 0.025 m above the body's top so that the body is not in
view, 15 degrees down.

| Robot | Body's height (`footprint.height_m`) | `x_m` | `y_m` | `z_m` | `pitch_deg` | `yaw_deg` |
| --- | --- | --- | --- | --- | --- | --- |
| `ev3-base` | 0.115 m | 0.08 (the model's ultrasonic is at 0.086) | 0 | 0.14 | 15 | 0 |
| `nxt-shooterbot` | 0.12 m | 0.08 | 0 | 0.145 | 15 | 0 |
| `ev3-track3r` | 0.107 m | open: its front is not read | 0 | 0.13 | 15 | 0 |

For the EV3 base the camera's own body is not in the centre column of the image: the floor depth
matched the analytic value to 1e-6 m for 0 to 2 m. The edge columns were not checked. Section 2.7's
note that the bare EV3 base pitches 20 degrees onto its nose when braked hard means the real
camera's
pitch moves with the chassis; the revision's render reads the chassis's own state, so it moves too
(Q-D).

#### R4. The profile keys

The augmented robot's profile gets **one sensor block, `sensors.depth_camera`**, of the existing
kind
`depth_image`. I checked that `runfile.profile.load_profile(path, "sim")` accepts the block below on
a
copy of the EV3 base's profile (2026-12-25, scratch file): every number needs a provenance entry,
and
the block needs `measured` and `why`. Rule 1 applies: the renderer's size, field of view and pose
come
from here and from nowhere else.

| Key | Value | Provenance | Source and `measured` note |
| --- | --- | --- | --- |
| `kind` | `depth_image` | chosen | the existing kind (`profile.py`, `SENSOR_KINDS`) |
| `sensor` | `oak` (or `d435`, Q-A) | chosen | the sensor page's id, which names the kit variant; no new key (a `kit` key was refused by the loader: `unknown fields ['kit']`) |
| `source` | the face's name for the render | chosen | open: the kind's other robots name a connection or a topic (Q-C) |
| `frame` | `depth_camera` | chosen | the message's frame id |
| `width_px`, `height_px` | 640, 480 | assumed | R2: MuJoCo's default buffer, 4:3, under the gateway's 1,024 px. Not a depth mode of either device, checked on neither |
| `hfov_deg` | 69.0 | datasheet | `colour_hfov_deg` of both pages (Luxonis and RealSense). `measured`: the datasheet's field of view is for the full sensor; at 640x480 an ISP crop or resize may change it, not checked |
| `encoding` | `uint16-mm` | chosen | RFC-0053 4.3's proposal |
| `range_min_m` | 0.4 (`oak`), 0.175 (`d435`) | assumed (`oak`), datasheet (`d435`) | `min_z_m` and `min_z_640x480_m` of the pages; the OAK's mode is not chosen, so the middle of its three values |
| `range_m` | 4.0 | chosen | the OAK's stated accuracy ends at 4 m, and the duck's `tof8x8.range_m` is 4.0 |
| `rate_hz` | 10 | assumed | R2 |
| `mount.x_m`, `y_m`, `z_m`, `pitch_deg`, `yaw_deg` | R3's table | assumed | R3; none measured, to be replaced when the kit is mounted and measured on the robot |
| `mount.roll_deg` | 0 | assumed | a level mount |
| `noise`, `impairment` | absent | none | see below |

**What is derived and not stored:** the vertical field of view the renderer takes,
`fovy = 2 * atan(tan(hfov / 2) * height / width)` (69 degrees at 640x480 gives 54.54), and the focal
lengths `fx = fy = (height / 2) / tan(fovy / 2)`, `cx = width / 2`, `cy = height / 2`. One function
computes them, so the profile's `hfov_deg` is the only number.

**Depth range and noise, if the render adds impairment (RFC-0053 Q23).** The renderer's depth is
clean geometry and returns 0 only beyond its far plane (30 m in the run). So the first build adds
none: `camera.image` answers `impairment: {applied: false, preset: null}`. The profile's
`depth_image`
kind has **no `impairment` field today** (the loader refused it: `unknown fields ['impairment']`),
and
the sensor pages hold `sim.mujoco.depth_noise_px` as `null`, "not fitted". When a noise is added,
its
number is the sensor page's fitted value (RFC-0042 section 3.6, RFC-0043 section 3: this RFC's trim
of 2026-12-19 gave the noise to the Workshop), and the profile adds an `impairment` field, which is
a
change to `runfile.profile` (Q-F). The face zeroes a depth below `range_min_m` or above `range_m`;
the
renderer does not.

#### R5. The host-side wiring

RFC-0053 4.4 lists the files; this revision adds what it fixes.

- **A `camera` socket for an augmented robot, and an image socket.** The `mujoco` kind's `socket_of`
  gives `robot` and `depth` only (`libs/simhost/src/outpost_host/mujoco.py:147-150`; `kinds.py`
  `socket`). It gains `camera` (`host.py`'s `SOCKETS` already has it) and the perception-only image
  socket 4.4 names, **only when the robot's profile declares a `depth_image` sensor**. A vanilla
  robot's
  host still answers `None` for both.
- **The render is served from the truth side.** The renderer needs the MuJoCo model and data, and
  `MjWorld` lives in the gate program (`nxt-web --sim`, `ev3-gate`). The gate program gains a render
  call on its **truth protocol**, which the face asks, as 4.4 says ("a render through the truth
  protocol"). The face stamps `frame.id`, `captured_at_ns` and `origin: "sim"`, encodes PNG,
  converts
  depth to `uint16-mm` and answers `camera.image`. **RFC-0053 4.2 says "in the face's process"; 4.4
  says the gate program. The two disagree, and this revision follows 4.4 (Q-D).**
- **The offscreen buffer** is set in the model from the profile's `width_px` and `height_px`
  (`spec.visual.global_.offwidth`, `offheight`); `MjWorld` sets neither, and a render over 640x480
  raises today.
- **`camera.detect` stays on seam 7, unchanged.** The face's `hello`, `camera.info` and
  `camera.detect` are as RFC-0053 4.2 leaves them. What `camera.detect` answers for an augmented
  LEGO
  is Q-I.
- **`camera.image` on a robot with no kit** is `unavailable` with reason `no_camera`. For a vanilla
  robot there is no image socket at all, so the question does not arise on the wire; the answer is
  for a
  face that is started without a render.

#### R6. What a vanilla LEGO robot keeps

No `depth_camera` block, no image socket, no face started for it (`outpost-runner face` exits today
for a host with no camera socket: `libs/runner/src/outpost_runner/face.py:32-35`), no perception
process started for it, and its profile bytes are unchanged. AGENTS.md rule 5 applies in the cheap
form: the before and after of the vanilla robots are
`make test-core-path ROBOT=nxt-shooterbot ENV=mujoco` and `ROBOT=ev3-base`, which must be identical
in
what they report.

#### R7. Tests

1. **The render-to-projection check** (a test in `libs/mujoco/tests`, beside the renderer's own
   `test_render.py` on `b2-vision`): an augmented world, the robot at a known pose with a non-zero
   yaw,
   a box at a known world point; build the camera from the profile's block (size, `hfov_deg`,
   mount);
   assert that `project` of the box's centre lands within 1 pixel of the centroid of the box in the
   segmentation image, and that the depth at that pixel, after the `uint16-mm` conversion, is within
   2 mm of the z `project` gives. Run it at pitch 0 and 15 degrees and at two yaws, so a swapped
   sign
   fails it. The floor version of this was run by hand on 2026-12-25 (R3); the box version was not.
2. **The profile chain:** the profile's `hfov_deg` and size give the `fovy` and the intrinsics
   above,
   and the answer's `intrinsics` equal the renderer's `Camera` properties.
3. **A robot with no kit:** the vanilla profiles load with no `depth_camera`;
   `outpost_host.socket(host,
   "image")` is `None` for each vanilla host; a face with no render answers `camera.image` with
   `{status: "unavailable", reason: "no_camera"}`; and the perception process refuses it. The face's
   `check_face` covers both answers (RFC-0053 4.6, step 1).
4. **Rule 5:** the vanilla core-path runs before and after (R6).

#### R8. Order of build

1. `outpost_mujoco.render` lands on `main` (the computer vision session; it is built and tested on
   `b2-vision`).
2. The profile and the registration of the first augmented robot (R4, Q-B, Q-C); `runfile.profile`
   gets nothing new unless Q-F is answered yes.
3. The gate program's render on its truth protocol, with R7's first two tests.
4. The host sockets and the face's image method, **in the same commit as RFC-0053 Q14's contract
   bump**
   (4.6: the bump lands with the first server of `camera.image`).

#### R9. Open questions

- **Q-A. Which camera and which kit.** The OAK-D Lite or the D435f (R2). The robotics lab session is
  writing a section 2.8, "Augmentation kits", with the operator's plan of 2026-12-25 (a Pi 5 and an
  OAK-D Lite; a Jetson and a D435f; the iPhone), and it was **not on `main` when this was written**.
  Recommended: the OAK-D Lite on the Pi 5 kit, as the likely first kit; the render's geometry is the
  same either way (69 degrees), so a change later moves `sensor`, `range_min_m` and the size. Not
  decided.
- **Q-B. Which robots first.** Recommended: the EV3 base only (its core path is verified, its model
  carries the sensor sites, and section 2.7 puts the phone and camera on it); the NXT and the
  Track3r
  after. The Track3r's real variant has no values, so its augmentation is simulator-only.
- **Q-C. How "a body with a kit" is registered.** If the kit is a block in `ev3-base`'s own sim
  variant, the vanilla robot stops being vanilla. Recommended: a separate registered robot (for
  example `ev3-base-oak`) that uses the same body and a profile of its own. Not verified: whether a
  registration may point at another robot's `robot.xml`, and how the two profiles are kept from
  drifting (the registry has no `extends`: I found none).
- **Q-D. Where the render runs.** The gate program (R5, follows RFC-0053 4.4) or the face's process
  (4.2). The face reads a pose from the truth, and a pose is x, y and yaw; only the gate's `MjData`
  has the chassis's tilt and the track joints. Recommended: the gate program. RFC-0053's owner to
  reconcile 4.2 and 4.4.
- **Q-E. One pinhole for colour and depth.** Recommended for the first build, because it needs no
  second render; the cost is that the depth's field of view is the colour's (69), not the stereo
  pair's (73 or 75).
- **Q-F. Where the depth noise lives.** The page's `sim.mujoco.depth_noise_px` (null, not fitted)
  and
  a new `impairment` field on the profile's `depth_image` kind. Recommended: none in the first
  build;
  decide when a real recording fits a noise (RFC-0042 stage 5).
- **Q-G. The mount's `z_m` reference.** The floor (R3, as the NXT's ultrasonic), or the chassis
  frame
  (as the EV3's ultrasonic site is: its `mount` has `x_m` and `y_m` and the site's z is in the
  chassis
  frame). The two LEGO profiles differ today. Recommended: the floor, for one meaning across robots.
- **Q-H. The kit's mass.** The camera has none in the simulator in this revision, so an augmented
  robot's physics are the vanilla robot's. Section 2.7's deck and tipping check (step 7) is where it
  is
  modelled. Recommended: leave it, and say so in the augmented profile's `measured`.
- **Q-I. What `camera.detect` answers for an augmented LEGO.** `CameraServer` builds its detector
  from
  `robots.profile(variant).get("sensors.camera", {})` and `SimCamera` keeps defaults in code for any
  key it is not given (`DEFAULTS`, `sim_camera.py:52`), which would be constants in code (rule 1).
  The
  LEGO profiles have no `sensors.camera`. Options: the face answers `detections: []` always; or the
  augmented profile gets a `sensors.camera` block (the duck's stand-in detector, from the truth).
  The
  first needs no profile value. Not decided.
- **Q-J. The iPhone kit's camera** has colour and a LiDAR depth (the `tof-zones` lesson). Not
  in this revision: it would be a second simulated camera with its own profile.

#### R10. Not verified

- Every mount value (R3) and `rate_hz`; the size 640x480 against either device's depth modes; the
  field of view at 640x480 against the full-sensor datasheet figure.
- The renderer on a gate program's world, on a world with boxes, and on any LEGO robot other than
  the
  EV3 base (an empty 6 m square world with the EV3 base's `robot.xml`, MuJoCo 3.10.0, EGL,
  2026-12-25).
- That a registration can share another robot's body (Q-C); the face and the gate's truth protocol
  carrying the render (no code written); a 1 to 2 MB answer on the face's socket.
- That the pose and the capture time of a frame are one instant (`MjWorld` has no lock that I
  found).
- The camera's mass and its effect on the robot (Q-H); the EV3's own body in the edge columns of the
  image.
- RFC-0053 4.3's keys are proposals; this revision follows the changes in CAMERA-IMAGE-CHECK and
  stands or changes with them.
