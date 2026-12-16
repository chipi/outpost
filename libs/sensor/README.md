# libs/sensor: the sensor reader (`outpost_sensor`)

One program owns a depth camera ([ADR-0042](../../docs/adr/ADR-0042-one-sensor-viewer.md) decisions
2 to 4, 6 and 7). It opens the device with the maker's SDK, serves the streams to a browser as the
Foxglove WebSocket protocol, answers a JSON-RPC control seam, and computes the numbers (rate, drops,
fill, a region's depth) at the source. Built for the Workshop's desk mode (V2 of
[WORKSHOP-BUILD-PLAN](../../docs/wip/WORKSHOP-BUILD-PLAN.md)). The contract is [CONTRACT.md](CONTRACT.md).

Imports: the standard library, `numpy`, `foxglove` (the SDK) and each driver's own SDK, and nothing
else of the lab. Python 3.12 or later.

## Run

```sh
uv sync --frozen                       # add --extra oak and/or --extra realsense for the SDKs
uv run outpost-sensor drivers          # what is registered, its api and kinds, whether its SDK imports
uv run outpost-sensor list             # the devices plugged in: identity, link, calibration hash
uv run outpost-sensor list --fake      # the fake driver's device, no hardware
uv run outpost-sensor serve --device fake --name cam --ws-port 0 --control-port 0 --start depth,color
```

`serve` prints the ports it took. There is no default port: both are required, `0` is a free one.
Both listen on `127.0.0.1` only and refuse any other host. Open `ws://127.0.0.1:<port>` in
Lichtblick or Foxglove to see the channels. Ctrl-C stops the streams and releases the device.

`--extra realsense` installs `pyrealsense2` on Linux only. On the Mac, `pyrealsense2` has no
official wheel (see [CAMERAS](../../docs/wip/lego-v1/CAMERAS.md)): the RealSense driver reports
"sdk missing" there, and the OAK driver works.

## Tests

```sh
cd libs/sensor && uv run --frozen python -m unittest discover -s tests -v
```

All of them run on the fake device (no hardware, free ports only). The OAK and RealSense drivers
are written from their SDKs' docs and have **not been run against a camera**; their lines to check
first are marked `CHECK` in `drivers/oak_device.py` and `drivers/realsense_device.py`.

## Layout

| File | What |
| --- | --- |
| `device.py` | the driver interface (`Device`, `Driver`, `DRIVER_API`), the data types |
| `registry.py` | finds drivers through the entry-point group `outpost_sensor.drivers` |
| `drivers/` | `fake` (every test), `oak` and `realsense` (each a declaration and a `*_device` that imports the SDK) |
| `conformance.py` | the kit a driver passes to be accepted |
| `stats.py` | rate, drops, fill, a region's mean and spread |
| `stream.py` | the browser face (Foxglove WebSocket) |
| `control.py` | the control seam (JSON-RPC over TCP) |
| `reader.py`, `cli.py` | the program: device, face, seam, pump; `outpost-sensor` |
