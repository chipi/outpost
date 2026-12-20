"""A stub that publishes foxglove.LaserScan on /lidar/scan, for the viewer's scan panel page test (test_viewer_scan_page.py): the Foxglove SDK's own server and channel, no
reader and no driver, so the panel is tested against the message and not against how the reader makes it. Run with the sensor's venv; it prints `browser face: ws://127.0.0.1:PORT`
and publishes 20 scans a second until SIGTERM or SIGINT.

The scan is scan_scene.Scene in REP-103 (a wall at 2 m, a block at 0.8 m on the left, a reading nearer than the 0.05 m minimum at the front, one beyond the 12 m maximum on
the right, none at the rear), in 360 beams from -pi, the range limits in the channel's metadata as the reader writes them. Flags: `nometa` leaves the metadata off (a scan
from another source); `images` publishes a colour image and a depth image after the first second, so the layout's order can be checked against the order they came in."""

import io
import math
import signal
import struct
import sys
import threading
import time

import foxglove
from foxglove import channels as fc
from foxglove import messages as fm
from PIL import Image

from scan_scene import Scene

BEAMS, MIN_M, MAX_M = 360, 0.05, 12.0
flags = set(sys.argv[1:])
SCENE = Scene()


def ranges() -> list[float]:
    out = []
    for i in range(BEAMS):
        r = SCENE.range_at(-math.pi + i * 2 * math.pi / BEAMS)
        out.append(math.nan if r == 0 else -math.inf if r < MIN_M else math.inf if r > MAX_M else r)
    return out


def main() -> int:
    ctx = foxglove.Context()
    scan = fc.LaserScanChannel("/lidar/scan", context=ctx, metadata={} if "nometa" in flags else {"scan.range_min_m": str(MIN_M), "scan.range_max_m": str(MAX_M)})
    color = fc.CompressedImageChannel("/lidar/color", context=ctx)
    depth = fc.RawImageChannel("/lidar/depth", context=ctx)
    server = foxglove.start_server(name="lidar", host="127.0.0.1", port=0, context=ctx)
    stop = threading.Event()
    for sig in (signal.SIGINT, signal.SIGTERM):
        signal.signal(sig, lambda *_: stop.set())
    print(f"browser face: ws://127.0.0.1:{server.port}", flush=True)
    jpeg = io.BytesIO()
    Image.new("RGB", (8, 6), (200, 80, 40)).save(jpeg, format="JPEG")
    r, started, n = ranges(), time.monotonic(), 0
    while not stop.is_set():
        ns = time.time_ns()
        stamp = fm.Timestamp(sec=ns // 10**9, nsec=ns % 10**9)
        scan.log(fm.LaserScan(timestamp=stamp, frame_id="lidar_scan", start_angle=-math.pi, end_angle=-math.pi + (BEAMS - 1) * 2 * math.pi / BEAMS, ranges=r,
                              intensities=[float(40 + n % 20)] * BEAMS))
        if "images" in flags and time.monotonic() - started > 1.0:
            color.log(fm.CompressedImage(timestamp=stamp, frame_id="lidar_color", data=jpeg.getvalue(), format="jpeg"))
            depth.log(fm.RawImage(timestamp=stamp, frame_id="lidar_depth", width=8, height=6, encoding="16UC1", step=16, data=struct.pack("<48H", *([1000] * 48))))
        n += 1
        stop.wait(0.05)
    server.stop()
    return 0


if __name__ == "__main__":
    sys.exit(main())
