# MVP 2: two modernised LEGO robots

**Status:** the operator's direction, 2026-12-21; nothing in it is built or bought. A note to
write the MVP 2 RFC from when the time comes, not a decision record.

## The direction (the operator, 2026-12-21)

- MVP 2 proceeds with **two LEGO robots, each modernised with a compute board and sensors**, and
  not with the TurtleBot3 Burger: the one the operator wanted slipped through. A Burger is still
  wanted and still looked for; it is not on MVP 2's path.
- SLAM starts on these robots, before any Burger, on ROS 2 (Jazzy, the version the lab plans for).
- The two robots are two learning projects, one per platform, to find each platform's limits:

  | | The Pi robot | The Jetson robot |
  | --- | --- | --- |
  | Compute | Raspberry Pi 5, 8 GB, Active Cooler | Jetson Orin Nano Super developer kit |
  | Depth camera | OAK-D Lite: stereo depth and inference on its own chip, which offloads a Pi with no GPU | Intel RealSense D435f: depth with no AI of its own; the Jetson's GPU does that |
  | SLAM | SLAM Toolbox on the lidar | Isaac ROS cuVSLAM (visual) and nvblox (3D map, a 2D slice to plan on), compared with SLAM Toolbox on the lidar |
  | Lidar | RPLIDAR C1 | a second C1 (below) |

- The robots also feed Recce (the operator's photogrammetry project) through the file contract
  agreed on 2026-11-23 (RFC-0025 §5.1; Recce's `docs/wip/robotics-lab-contract.md`): a run's
  keyframes, depth and believed camera poses (`source: belief`) as a capture set. The contract and
  Recce's own note still name the Burger as the source; that changes in Recce's repository by a
  message to it, not a commit from here.

## What the operator has (from the lab's notes; correct it if a part is missing)

A Pi 5 8 GB with its cooler, the 27 W supply and cards (PI-MODULE-PLAN.md); the Jetson Orin Nano
Super (DAY1-3-JETSON.md); the OAK-D Lite and the D435f (DAY1-1-CAMERAS.md); one RPLIDAR C1
(LIDAR-TRACK.md); one VL53L8CX 8x8 time-of-flight board; the NXT and EV3 bricks.

## What to buy for two full robots

| Part | Why | Note |
| --- | --- | --- |
| A second RPLIDAR C1 | both robots map at the same time with the same lidar, so the only difference compared is the platform | EUR 80 to 90 with VAT, seen 2026-12-08 |
| Two IMU boards (BNO085 class) | the NXT has no gyro; visual SLAM is better with one; the D435f has none (the D435if does: check the label) | cheap; the OAK-D Lite's IMU varies by revision |
| An NVMe SSD, 256 GB or more | the Jetson has no storage; Isaac ROS containers run to tens of GB | for its M.2 slot |
| A USB-C power bank, two 5 V/3 A outputs, 20,000 mAh or more | the Pi robot: one output for the Pi, one for the OAK-D Lite through a USB Y-cable (Luxonis's advice for Pi hosts); about 17 W planned | whether a bank cuts out at a low load is not checked |
| A battery pack for the Jetson | it takes DC in, not USB 5 V, about 7 to 25 W by NVIDIA's figures | read the kit's input range off its label or barrel jack before buying: not checked |

Optional: a Camera Module 3 for the Pi, if the OAK-D Lite's colour is too weak for Recce.
Mounts: printed plates or Technic brackets.

## What the comparison measures

The two robots run the same goals, course and MuJoCo scene through the same core path (AGENTS.md),
each with its own registration and profile (rule 1), every run in the Observatory: pose drift
against truth, map quality, CPU and GPU load and temperature, power drawn, frame rates, goals
reached. That is rule 5's before-and-after method across two platforms.

## Open, for the RFC

- Which LEGO robot carries which board. The Jetson is the heavier and needs a weight and tipping
  check in MuJoCo first (DAY1-3-JETSON.md); the tracked EV3 Track3r is the likelier carrier.
- The Jetson kit's DC input range, and whether a D435f runs from a Pi 5 at all.
- The simulated lidar, depth and IMU models (agreed 2026-12-20, not built): the comparison in
  MuJoCo needs them.
- Whether the OAK-D Lite's or the D435f's colour is good enough for photogrammetry.
  Recce asks (2026-12-21) for a first D435f capture set's colour resolution and whether
  auto-exposure was locked: those decide it.
- What a run records for Recce (colour and depth streams, the SLAM poses, the scan) and the export
  to a capture set; the round trip back as a place's stored map (RFC-0040) or a world (RFC-0048).
