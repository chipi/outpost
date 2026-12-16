# libs/sensor: the sensor reader (`outpost_sensor`)

One program owns a depth camera ([ADR-0042](../../docs/adr/ADR-0042-one-sensor-viewer.md) decisions
2 to 4, 6 and 7). It opens the device with the maker's SDK, serves the streams to a browser as the
Foxglove WebSocket protocol, answers a JSON-RPC control seam, and computes the numbers (rate, drops,
fill, a region's depth) at the source. Built for the Workshop's desk mode (V2 of
[WORKSHOP-BUILD-PLAN](../../docs/wip/WORKSHOP-BUILD-PLAN.md)). The contract is [CONTRACT.md](CONTRACT.md).

Imports: the standard library, `numpy`, `foxglove` (the SDK), `mcap` (the run format's own reader,
to list recordings; it brings `lz4` and `zstandard`) and each driver's own SDK, and nothing else of
the lab. Python 3.12 or later.

## Run

```sh
uv sync --frozen                       # add --extra oak and/or --extra realsense for the SDKs
uv run outpost-sensor drivers          # what is registered, its api and kinds, whether its SDK imports
uv run outpost-sensor list             # the devices plugged in: identity, link, calibration hash
uv run outpost-sensor list --fake      # the fake driver's device, no hardware
uv run outpost-sensor check --device oak   # the conformance kit against the real camera: every value read, each check PASS or FAIL with what it saw
uv run outpost-sensor serve --device fake --name cam --ws-port 0 --control-port 0 --recordings-port 0 --start depth,color
uv run outpost-sensor view --port 0 --ws ws://127.0.0.1:<ws-port> --control 127.0.0.1:<control-port> --recordings http://127.0.0.1:<recordings-port>/   # the standalone viewer page
```

`serve` prints the ports it took (the browser face, the control seam, and `recordings:
http://127.0.0.1:<port>/`, the reader's own recordings server). There is no default port: all three
are required, `0` is a free one. All listen on `127.0.0.1` only and refuse any other host. Open
`ws://127.0.0.1:<port>` in Lichtblick or Foxglove to see the channels. Ctrl-C stops the streams and
releases the device.

`view` serves the standalone viewer page (`libs/web/viewer`) on `127.0.0.1` and prints its URL;
`--port` is required (`0` is a free one) and `--ws` is the reader's browser face. With `--control`
the page also shows the device (identity, link, firmware, calibration hash) and may set a stats
region; without it the page is view only. It records nothing and never takes the controller. With
`--recordings` (the reader's recordings address) it also replays a recording:
`http://127.0.0.1:<port>/?recording=<file>` (the file from `record.list`) plays it in the viewer's
file source, the page reading the bytes from the reader's own recordings server; `view` forwards
nothing. It reads the viewer's files from this repository's `libs/web`, so it runs
from a checkout.

## Record and snapshot (V5a)

The reader writes recordings; a page asks, and writes nothing. A controller calls `record.start`
(`{streams, max_s?, decimate_hz?, note?}`: frames decimated to 5 a second unless told otherwise, at
most 300 s), `record.stop` and `snapshot`; anyone may read `record.status` and `record.list`. The
file is an MCAP file, `<sensor name>-<UTC timestamp>.mcap`, with the unit, the link, the calibration
and its hash, the settings in force and the note in its metadata; it opens in Lichtblick. The
details are in [CONTRACT.md](CONTRACT.md), "Recording and snapshots".

**Where the files go.** One folder for the reader, and it may be on any disk:

```sh
# an external disk (mounted at /Volumes/Sensors on the Mac, /mnt/sensors on Linux): the folder must exist
uv run outpost-sensor serve --device oak --name desk --ws-port 8788 --control-port 8787 --recordings-port 8789 --start depth,color \
  --recordings /Volumes/Sensors/recordings
# no --recordings: <state>/recordings, created on first use. --state DIR sets <state>; without it,
# ~/.local/state/outpost on Linux ($XDG_STATE_HOME if set), ~/Library/Application Support/outpost on macOS
uv run outpost-sensor serve --device oak --name desk --ws-port 8788 --control-port 8787 --recordings-port 8789 --state ~/workshop-state
```

A `--recordings` folder that does not exist (an unplugged disk) is **reported when a recording is
asked for, never created**, and `serve` says so when it starts. A recording or a snapshot is refused,
and a running recording stops cleanly with its file finished, when the disk has less than
`--min-free-gb` free (default 2, GB of 10^9 bytes). The files are uncompressed, so they are large:
a 640 x 480 depth stream at the default 5 a second is about 3 MB a second, up to about 900 MB in the
5-minute cap, and the full stream is six times that.

`--extra realsense` installs `pyrealsense2` on Linux only. On the Mac, `pyrealsense2` has no
official wheel (see [CAMERAS](../../docs/wip/lego-v1/CAMERAS.md)): the RealSense driver reports
"sdk missing" there, and the OAK driver works.

## Detections, and the model pin (V7)

A camera that runs a model on the chip (the OAK) offers a `detections` stream: boxes, classes,
confidences and, where depth is aligned, each box's distance, over the colour image, on
`/<name>/detections` (`foxglove.ImageAnnotations`; the model's sha256 in the channel's metadata),
recorded like any stream. Start it like one: `--start depth,color,detections`. **The device declares
its model by the sha256 of the model's archive, and the channel's metadata and a recording's header
name it** (AGENTS.md rule 7); the reader publishes and records nothing that does not. The details
are in [CONTRACT.md](CONTRACT.md), "Detections".

**The OAK driver runs one pinned model**, in `src/outpost_sensor/drivers/oak_models.py`:
`luxonis/yolov6-nano`, version `r2-coco-512x384`, for the RVC2 chip, archive sha256
`926124b2f926d644e8ce6fd1ea8f90c30ebfe569bdb17105055718299a426a00`. When the stream starts the driver
asks depthai's model zoo for exactly that version, hashes the file it gets and **refuses the stream,
saying why, when the hash differs**; it never asks for "latest" and never tries another version.
`tests/test_detections.py` checks the table's shape without depthai.

**Updating the model** is a reviewed change of that table, never a flag or a setting:

1. In a scratch venv (`uv venv scratch && VIRTUAL_ENV=scratch uv pip install depthai==3.13.0`), fetch
   the archive the new version names, with `useCached=False` and an empty cache folder
   (`DEPTHAI_ZOO_CACHE_PATH` or `cacheDirectory`): `dai.getModelFromZoo(dai.NNModelDescription(
   "<name>:<version>", platform="RVC2"), useCached=False)` returns the path of the archive.
2. Fetch it a second time into another empty folder and `sha256sum` both. The two must agree; if they
   do not, stop: there is no stable archive to pin.
3. Change `name`, `version`, `archive`, `size_bytes`, `sha256` and `source` of the `ModelPin`, and the
   `COLOR_SIZE` in `oak_device.py` if the model's input aspect changed (the colour stream has the
   model input's aspect, so its boxes land on it with no crop). Read the classes and input size from
   the archive and put them in CONTRACT.md's table.
4. Update `test_the_pinned_model_as_pinned_on_2026_12_16` in `tests/test_detections.py` to the new
   values, in the same change, so a pin cannot move without the test saying so.
5. A run against the camera follows: the stream starts, the boxes land on the objects, a box's
   distance is right against a tape measure. The old hash stays in the history, not in the table.

The fake has a model too: `drivers/fake_model.bin`, a small file that is not a network, whose sha256
is its identity. Changing it changes the hash `tests/test_detections.py` expects (`FILE_SHA256`).

## Tests

```sh
cd libs/sensor && uv run --frozen python -m unittest discover -s tests -v
```

All of these run on the fake device (no hardware, free ports only). The OAK and RealSense drivers
are written from their SDKs' docs and have **not been run against a camera**; their lines to check
first are marked `CHECK` in `drivers/oak_device.py` and `drivers/realsense_device.py`.

The viewer page's test needs a browser and runs apart: `make test-viewer-pages` (the Observatory's
Playwright; in `ci` and its pages job, not in `ci-fast`).

## Layout

| File | What |
| --- | --- |
| `device.py` | the driver interface (`Device`, `Driver`, `DRIVER_API`), the data types |
| `registry.py` | finds drivers through the entry-point group `outpost_sensor.drivers` |
| `drivers/` | `fake` (every test; its model is `fake_model.bin`), `oak` and `realsense` (each a declaration and a `*_device` that imports the SDK; `oak_models.py` is the OAK's model pin, with no SDK import) |
| `conformance.py` | the kit a driver passes to be accepted |
| `stats.py` | rate, drops, fill, a region's mean and spread |
| `stream.py` | the browser face (Foxglove WebSocket) |
| `control.py` | the control seam (JSON-RPC over TCP) |
| `recorder.py` | the recorder: `record.*` and `snapshot`, the recordings folder, the free-space minimum, the file's metadata |
| `view.py` | `view`: the standalone page's static server and its control proxy |
| `reader.py`, `cli.py` | the program: device, face, seam, pump; `outpost-sensor` |
