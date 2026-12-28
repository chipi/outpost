# ev3-gate: the EV3's gate, on the brick

One Python file, `ev3_gate.py`, that runs on a LEGO EV3 under ev3dev and serves the NXT gate's
protocol (JSON-RPC 2.0, one object per line, over TCP) so Mission Control's `ev3` adapter can drive
it ([RFC-0036](../../docs/rfc/RFC-0036-multi-robot.md) section 2.2). Standard library only, Python 3.5
syntax. Never run on a brick yet.

## On this machine, against the fake

```sh
make test-gate ROBOT=ev3-base            # the lease, the 0.6 s deadman, the 15 cm stop, the 3.5 syntax, the constants
make test-gate-mutants    # each safety rule broken on a copy; every mutant must be killed
python3 apps/ev3-gate/ev3_gate.py --fake --port 8001    # a fake brick to point Mission Control at
```

## On MuJoCo, on the workstation

`ev3_sim.py` is the workstation's wrapper: it loads the brick's `ev3_gate.py` from beside it and runs
it on a simulated brick, `ev3_sim_mujoco.py`, which drives the EV3 base model
(`robots/ev3-base/robot.xml`, through `outpost_mujoco.MjWorld`) in real time. The brick's file has no
simulator code in it. The gate's own rules run on the simulated brick: the 0.6 s deadman, the 15 cm
forward stop, the lease. It runs in the NXT gate's venv (`outpost-gate --robot ev3-base` starts it)
(MuJoCo and `outpost_mujoco`: `make sync-gate`)
and the meshes (`make ldraw-fetch build-robot ROBOT=lego`).

```sh
robots/nxt-shooterbot/.venv/bin/outpost-gate --robot ev3-base --env mujoco --model robots/ev3-base/robot.xml \
    --world scenes/apartment/scene.json --start 0 2 90 --bind 127.0.0.1:8101 --truth-port 8100
```

`--world` is a scene.json (default: a bare floor), `--start` is x, y in metres and yaw in degrees.
The world's truth is not on the gate's port (ADR-0040 decision 8): the wrapper serves it over HTTP
on `--truth-port`, read-only and with no lease, as `outpost-gate --env mujoco` serves the NXT's.
`GET /api/sim/truth`
answers `{wall_ns, pose: [x, y, yaw], z, sim_time}` (the chassis from the world, and the world's own
time: a run whose simulator lost time has no verdict) and `GET /api/sim/geometry` the
wheel diameter and the effective track width the model's own odometry needs (measured by a turn on
the spot, a few seconds). `robot.state` says `simulated: true` and `fake: false`.

For a robot whose profile declares a depth camera (`robots/ev3-base-oak`, RFC-0039's revision of
2026-12-25) `GET /api/sim/render` answers `{wall_ns, pose, z, width, height, rgb, depth, camera}`:
the camera's RGB (base64 of the uint8 pixels) and depth (base64 of little-endian float32 metres
along the optical axis, 0 where nothing is in range), with the pose of the same instant. The
render is taken under the gate's lock after the world is advanced, on a copy of the world's state;
the lock is let go before the drawing, which runs in one thread that owns the GL context
(`MUJOCO_GL=egl`, which the host service sets) under a timeout of 10 s, at most 10 renders a
second. A robot with no camera answers 404 `no_camera`, a render that fails or stalls 500
`render_failed`. A render that times out abandons its thread (a daemon, stuck in the driver, its
context leaked): the next render has a fresh thread and a new renderer, so a driver that hung once
does not cost the camera for the rest of the run. After 3 such abandonments every render answers
`render_failed` with the detail "restart the gate", at once. `GET /api/sim/posture` (RFC-0039 R7)
answers the chassis's pitch and roll, their peaks since the first read, each drive element's floor
contact and longest lift-off, and the centre of mass with the tipping lines. Both are served only
with `$OUTPOST_TRUTH_TOKEN` set (403 without). No overlay and no segmentation. Like the rest of
the truth it is on the truth port only, with the token; `outpost-runner image-face` is its one
client.

What the simulated sensors are, none of it measured on a brick:

- Positions: the wheel joints' degrees, positive going forward.
- Speeds: the wheel joints' angular speed in degrees per second, positive going forward.
- Gyro: the chassis yaw, accumulated without wrapping from zero at start, in degrees and degrees
  per second, clockwise positive (ev3dev's gyro is believed to count that way; not verified), so a
  left turn reads negative. No drift, no noise.
- Range: the ultrasonic site's ray fan (30 degrees, 9 rays), whole centimetres, 255 as none.
- Battery: 7400 mV, fixed and simulated.
- Motors: a falling power slews at 250 per second (see RFC-0037's Discussion): the model's hard
  stop tips the robot onto its nose.

Mission Control reaches it as the EV3 base's `mujoco` environment (an installation entry; the host
service brings it up); `make test-core-path ROBOT=ev3-base ENV=mujoco` is the end-to-end test
through the host's kind `mujoco`
(`gate_program` `ev3-gate`), and `make test-core-path ROBOT=ev3-base ENV=mujoco` the operator's path.

## On the brick (not tried yet)

1. Flash ev3dev to a microSD card (2 to 32 GB, SDHC) and boot the EV3 from it; the LEGO firmware
   stays untouched, and taking the card out returns to it.
2. Give it a network: a USB Wi-Fi dongle ev3dev supports, or the USB cable as a network link.
3. Copy the file and run it on the link's address (there is no authentication: a network you trust):

   ```sh
   scp apps/ev3-gate/ev3_gate.py robot@ev3dev.local:
   ssh robot@ev3dev.local python3 ev3_gate.py --host 0.0.0.0 --port 8001 --left outB --right outC
   ```

4. In the installation, give the registered robot's `real` environment entry and set
   `robots.<robot>.connections.ev3-gate` to the brick's address and port.

## What it does on the brick

- No `robot.move` for 0.6 s brakes the motors; a closed connection that held the lease brakes them.
- A range sensor (ultrasonic or IR) under 15 cm stops forward motion; turning and reversing stay
  allowed. A range sensor that cannot be read stops forward motion too.
- STOP needs no lease and is never refused.

## What `robot.state` carries about the motors

`left` and `right` are the commanded duty cycles, percent, and `powers` is the same by joint name: a
power, never an angle. `positions` and `joints` (radians) are the tacho's, by joint name. `motors` is
the port each wheel's motor is on, the letter of ev3dev's `outB` (`--left`, `--right`), as nxt-web's
status has it; `tacho` is `positions` keyed by those ports, the shape the NXT's gate reports, which
`libs/legoconnect` dead-reckons from. `speeds` is the tacho's measured speed in degrees per second
(ev3dev's `speed` is counts per second, read with `count_per_rot`), and `joint_velocities` the
same in radians per second by joint name. All of it is added to the old keys; none is renamed.

## Not verified

The sysfs paths and modes (`tacho-motor`, `lego-sensor`, `GYRO-G&A`, `US-DIST-CM`, `IR-PROX`, the
battery's `voltage_now`) are from ev3dev's documentation; the IR percent-to-centimetre factor is
assumed; motor polarity has no invert option; Python 3.5 on ev3dev's last release is believed, not
checked. A SIGKILL leaves `run-direct` motors running (SIGTERM and Ctrl-C brake them; not tested).
