# The depth cameras: notes from the desk

**What this is:** the running record of the OAK-D Lite and the D435f off the robot, kept as we go;
the plan it follows is [Day 1, part 1](../DAY1-1-CAMERAS.md). Nothing here is lab code: the
cameras run only in their makers' tools, outside the lab's project venvs. The Workshop's live mode
and the camera adapters ([RFC-0042](../../rfc/RFC-0042-the-workshop.md)) are not built.

## Machines

| Machine | Role today | Camera software |
| --- | --- | --- |
| MacBook Pro (`markos-macbook-pro-1`) | the desk: cameras plugged in here, viewers on its screen | librealsense 2.59.2 (Homebrew), `realsense-viewer` v2.59.2.0; depthai 3.13.0 in `~/cameras/oak` (Python 3.12.13) |
| GMKtec EVO-X3 (`omarchy`) | the lab's workstation, reached over SSH | librealsense 2.58.1 (AUR, built locally), depthai 3.13.0 in `~/cameras/oak` (Python 3.12), the `03e7` udev rule; no camera plugged in yet |

## Installs

### The X3 (Arch-based)

- `usbutils` (pacman), for `lsusb -t`.
- **librealsense 2.58.1 from the AUR, with a local fix.** The AUR package also downloads two
  firmware images from `librealsense.intel.com`, a name that no longer resolves (Cloudflare and
  Google DNS: no record, 2026-12-15); RealSense left Intel and the source is now at
  `github.com/realsenseai/librealsense`. The fix in `~/.cache/yay/librealsense/PKGBUILD`: drop the
  two firmware entries from `source=()` and `sha256sums=()`, and the `cp ... build/common/fw/` lines
  from `prepare()`. Nothing in v2.58.1's CMake reads those files. `makepkg --verifysource` passed
  after the edit. `makepkg` does not build in parallel here (`MAKEFLAGS` unset, 32 cores):
  `MAKEFLAGS="-j$(nproc)" makepkg -sif`.
- **depthai 3.13.0** (the system Python is 3.14):
  `uv venv --python 3.12 ~/cameras/oak && uv pip install --python ~/cameras/oak depthai`.
- **udev rule for the OAK-D Lite:** `/etc/udev/rules.d/80-movidius.rules`,
  `SUBSYSTEM=="usb", ATTRS{idVendor}=="03e7", MODE="0666"`. librealsense's own rules came with the
  package.

### The Mac

- `brew install librealsense` (bottles for Apple Silicon only).
- The RealSense tools need `sudo` on macOS: without it `rs-enumerate-devices` finds no device and
  the viewer has none to open.
- The official `pyrealsense2` has no macOS wheel on PyPI; `pyrealsense2-macosx` (2.56.5, Apple
  Silicon, unofficial) exists, not tried.
- depthai has macOS wheels (arm64 and x86_64).

## Cables

| Cable | Link the D435f reports | Use |
| --- | --- | --- |
| The D435f's own (USB-A to USB-C), through a hub | 3.2 | good; the hub is needed because the Mac has only USB-C |
| GoPro USB-C to USB-C | 2.1 (to be confirmed per cable) | charging only: depth capped at 640x480 15 fps |
| Third-party USB-C to USB-C | 2.1 (to be confirmed per cable) | as above |

How to test a cable: the D435f straight into the Mac, viewer closed, then
`sudo rs-enumerate-devices -s | grep -iE "usb type|name"`: `3.2` good, `2.1` USB 2 only, nothing
no data. To buy: USB-C to USB-C, 1 m or shorter, marked USB 3.2 Gen 1 (5 Gbps) or Gen 2 (10 Gbps);
"60 W / 100 W" alone usually means USB 2 data.

## The D435f

| Fact | Value | Source |
| --- | --- | --- |
| Serial | read; kept in the units file, not here (2026-12-18) | `rs-enumerate-devices`, 2026-12-15 |
| ASIC serial | 320143021493 | same |
| Firmware | 5.17.3.10 | same; newer than the 5.17.0.10 the AUR package bundles, so no update before measuring |
| Product ID | 0B07 | same |
| IMU | none (`IMU_Unknown`) | same; the D435f has none, the D435if does |
| Depth modes on USB 3 | up to 1280x720 at 30, 848x480 at 90, 848x100 and 256x144 at 300 | same |
| Colour modes | up to 1920x1080 at 30, 960x540 and below at 60 | same |
| Calibration file | `~/cameras/d435f-calibration.txt` on the Mac (`sudo rs-enumerate-devices -c`) | saved by the operator |

**Factory calibration** (`~/cameras/mac/d435f-calibration.txt` on the X3, copied from the Mac,
593 lines, `rs-enumerate-devices -c`):

| Value | Reading |
| --- | --- |
| Stereo baseline | 50.09 mm (Infrared 1 to Infrared 2, translation −0.0500882 m on x) |
| Depth 848x480 | fx = fy 427.45, principal point (426.96, 236.27), FOV 89.53° x 58.62°, no distortion terms |
| Colour 640x480 | fx 608.31, fy 608.36, principal point (327.32, 254.94), FOV 55.49° x 43.04° |
| Depth to colour | 14.72 mm on x (0.016 mm on y, 0.17 mm on z); rotation within 0.31° |

The colour camera's field of view is much narrower than depth's: at 640x480 the colour image covers
the middle of the depth image only.

**Session 1, 2026-12-15, the Mac, through the hub, USB 3.2:**

- Depth 848x480 at 30 Z16, laser emitter on, auto exposure, no post-processing; colour 640x480 at
  30 RGB8.
- **Depth and colour together drop frames:** spikes of 2 to 4 drops a second, one of about 12.
  **Depth alone: no drops** while watched, a short window, not a full minute. Reading: bandwidth on
  the hub path; not yet separated from the Mac's USB path (needs a 3.2 cable straight into the Mac).
- On USB 2 (the GoPro cable), the viewer offered only 640x480 at 15 fps.
- The viewer's log: at start, `failed to open usb interface: 0` and `3`, `acquire_power failed`,
  `Error when updating option`, all in one second, after which both streams ran; later one
  `global_timestamp_reader ... time_diff_keeper` error (the host-to-camera clock alignment, which
  matters for syncing frames, not for viewing).
- The point cloud has holes (no depth) on dark and shiny surfaces, around the lamps and at edges:
  what the wall test measures, left as it is.

## The OAK-D Lite

| Fact | Value | Source |
| --- | --- | --- |
| Device id | read; kept in the units file, not here (2026-12-18) | `dai.Device.getAllAvailableDevices()`, depthai 3.13.0, 2026-12-15 |
| Platform | Myriad X (`X_LINK_MYRIAD_X`), over USB (`X_LINK_USB_VSC`) | same |
| Calibration file | `~/cameras/oakd-lite-calibration.json` on the Mac (`readCalibration().eepromToJson()`), copied to `~/cameras/mac/` on the X3 | saved, factory |
| Board | DM9095 rev R3M2E5, product OAK-D-LITE-AF, calibrated 2025-10-12 (`batchTime`), calibration format version 7 | the calibration file |

**Factory calibration** (depthai's units: translations in cm):

| Value | Reading |
| --- | --- |
| Cameras | socket 1 (CAM_B) the left mono, socket 2 (CAM_C) the right mono, both calibrated at 640x480 with a stated HFOV of 72.9°; socket 0 (CAM_A) the colour camera at 4208x3120, HFOV 68.8° |
| Stereo baseline | 7.47 cm (left to right, −7.473 cm on x); stereo rectification left 1, right 2 |
| Left mono 640x480 | fx = fy 459.57, principal point (331.56, 231.12) |
| Right mono 640x480 | fx 457.14, fy 456.99, principal point (341.86, 227.01) |
| Right mono to colour | 3.72 cm on x |

The OAK-D Lite's baseline (74.7 mm) is half again the D435f's (50.1 mm): for the same disparity
error, its depth error at a distance is smaller, and its minimum range is larger. The wall test
measures both.

**Session 1, 2026-12-15, the Mac, a USB-C to USB-C cable straight in:**

- depthai on the Mac: Python 3.12.13, `uv venv` plus `uv pip install depthai` (3.13.0, numpy 2.5.5).
- With a USB-C to USB-C cable the link was USB 2: `getUsbSpeed()` returned `UsbSpeed.HIGH`
  (480 Mbit/s).
- **With the D435f's setup (its USB-A cable, through the hub, the D435f unplugged) it is USB 3:**
  `UsbSpeed.SUPER`; the device's name moved from `1.1` to `0.1.4` (the hub's port).
- The calibration was saved on both links (the second overwrote the first; the factory values are
  the same).
- **OAK Viewer 1.6.3** (Luxonis's desktop app, built on depthai v3, macOS 12+ arm64 and x86_64)
  connects: `<device id> (USB 0.1.4)`, RVC2, model **OAK-D-LITE-AF** (the autofocus colour
  camera). Its "Stereo 3D" pipeline streams depth at 640x400 and a coloured point cloud, the same
  room the D435f saw.
- What the depth shows: holes on plain and dark surfaces and around the lamps, blocky edges, and a
  noisy lower band (the near floor and table). The OAK-D Lite has no IR projector (passive
  stereo), so plain surfaces are expected to have more holes than on the D435f; the wall test is
  where the two are compared, not by eye.
- **Vision AI** (the viewer's pipeline): object detection on the camera's Myriad X over an H.264
  colour stream at 1024x576; the Mac does none of the inference. The labels are COCO class names
  (chair, dining table, tv), so a general detector; which model is loaded was not read ("Swap
  Model" shows it). Seen in one screenshot: the painting labelled "tv 45%", wooden railings
  labelled "chair" at 30 to 75%, the table as "dining table 52%". Why it matters later: on a Pi 5
  the camera would send boxes, not frames to a network; and the duck's semantic map (ADR-0019,
  RFC-0016) takes camera sightings, which a real camera would feed through the profile and the
  camera seam. Not designed; noted only.
- **Dynamic Calibration was run, 2026-12-15 19:57, and is now on the device.** The viewer flashes
  a recalibration to the device by itself; its list holds "Factory" (19:54), "Calibration 1,
  External" (19:54) and "Calibration 3, Recalibration" (19:57, **Used**), and any of them can be
  restored from that panel. What it reported: "Calibration Finished", "Fill Rate And Accuracy Was
  Improved"; Sampson epipolar error 0.68 px → 0.32 px; rotation changed by X 0.10°, Y 0.07°,
  Z 0.02°; a "theoretical depth improvement" of 1.57 % at 1 m, 3.18 % at 2 m, 8.41 % at 5 m,
  18.43 % at 10 m (the tool's own estimate, not measured).
  `~/cameras/oakd-lite-calibration.json` was saved before this, so it holds the factory
  calibration. The wall test must name which calibration was active.
- **The pipeline graph** (the viewer's "Pipeline Graph", Dynamic Calibration's pipeline): three
  `Camera` nodes (the colour camera and the two mono cameras), one `StereoDepth` fed by the two mono
  cameras, `VideoEncoder` nodes (H.264) on the camera outputs, and `XLinkOut` nodes carrying each
  stream to the host. Depth, encoding and detection run on the device; the host receives streams.

## Day 1's checklist

- [x] D435f streams depth and colour (with drops when both are on, through the hub)
- [ ] D435f a minute of depth and colour without drops
- [x] D435f calibration saved (the operator, 2026-12-15; the file not read by me yet)
- [x] OAK-D Lite on USB 3 (`SUPER`)
- [x] OAK-D Lite streams depth and colour (OAK Viewer; drops not checked)
- [x] OAK-D Lite calibration saved
- [ ] The wall test, both cameras (0.3, 0.5, 1, 2, 3 m and the textured surface at 1 m)

## Not covered

- Whether Dynamic Calibration's improvement is real: its numbers are its own estimate; the wall
  test on the factory and the recalibrated calibration would measure it.
- Vision AI: one screenshot, no count of detections or false positives, the model not identified.
- The OAK-D Lite: streamed in OAK Viewer, read from one screenshot; its frame rate and drops not
  checked.
- "The factory values are the same" on both calibration saves: assumed (they come from the
  device's EEPROM), the two files were not compared.
- No camera has been plugged into the X3: its installs are checked (`pacman -Q librealsense`,
  `import depthai`) but have not seen a device.
- Only two of the operator's USB-C cables were tried, and their speed was read from the viewer's
  badge once each, not with the test above.
- The drops with depth alone were watched for a short window, not timed.
- Whether 5.17.3.10 is the latest D435f firmware: not checked.
