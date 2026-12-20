"""A stub that publishes /phone/imu (outpost.Imu) and /phone/pose (foxglove.PoseInFrame), for the viewer's IMU and pose panel page test (test_viewer_imu_pose_page.py). The
channels are the reader's own classes (stream.ImuChannel, stream.PoseChannel) over the Foxglove SDK's server, no driver and no device, so the panels are tested against the
messages the reader makes. Run with the sensor's venv; it prints `browser face: ws://127.0.0.1:PORT` and publishes until SIGTERM or SIGINT.

The IMU is 50 samples a second of a constant turn rate (0.5, -0.25, 1.0 rad/s), a constant acceleration (0.1, 0.2, 9.81 m/s^2), the field (20, -5, 40 uT) and the orientation
(0.1, 0.2, 0.3 rad as roll, pitch, yaw); the pose circles the session's origin in x and z (ARKit's y is up) at 1 m radius, 10 a second, the camera looking along its direction
of travel. Flags: `phone` also publishes /phone/phone_status (outpost.PhoneStatus, stream.PhoneStatusChannel) twice a second: thermal fair, battery 0.5, charging, 120.5 % CPU, the imu at 50 Hz and
the pose at 9.5 Hz with 3 drops, tracking normal; `phonebare` the same from a phone that gives no battery and no charging state, with thermal serious and tracking limited (excessive_motion);  `noorient` gives no orientation (the covariance's -1); `nomag` no magnetic field; `nopose` advertises the pose channel and publishes nothing (a phone whose
tracking is never normal); `posestops` stops the poses on SIGUSR1 (tracking lost); `others` also publishes a colour image, a depth image and a scan after the first second, so the layout's order can be checked."""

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

from outpost_sensor.device import ImuSample, PoseSample, StreamMode
from outpost_sensor.stream import ImuChannel, PhoneStatusChannel, PoseChannel

flags = set(sys.argv[1:])
TURN, ACCEL, FIELD = (0.5, -0.25, 1.0), (0.1, 0.2, 9.81), (20.0, -5.0, 40.0)
RPY = (0.1, 0.2, 0.3)


def quaternion(roll: float, pitch: float, yaw: float) -> tuple[float, float, float, float]:
    cr, sr, cp, sp, cy, sy = math.cos(roll / 2), math.sin(roll / 2), math.cos(pitch / 2), math.sin(pitch / 2), math.cos(yaw / 2), math.sin(yaw / 2)
    return (sr * cp * cy - cr * sp * sy, cr * sp * cy + sr * cp * sy, cr * cp * sy - sr * sp * cy, cr * cp * cy + sr * sp * sy)


def transform(a: float) -> tuple[float, ...]:
    """Column-major 4 x 4: the camera at (sin a, 0, cos a - 1) (a circle through the origin), its -z axis along the direction of travel."""
    fx, fz = math.cos(a), -math.sin(a)   # the direction of travel (the derivative of the position)
    # the camera's z axis is -forward and its y is up
    zx, zz = -fx, -fz
    xx, xz = zz, -zx   # x = y cross z, with y = (0, 1, 0)
    return (xx, 0.0, xz, 0.0, 0.0, 1.0, 0.0, 0.0, zx, 0.0, zz, 0.0, math.sin(a), 0.0, math.cos(a) - 1.0, 1.0)


def main() -> int:
    ctx = foxglove.Context()
    imu = ImuChannel("phone", StreamMode("imu", "imu", 0, 0, 50, "outpost.Imu"), ctx)
    pose = PoseChannel("phone", StreamMode("pose", "odometry", 0, 0, 10, "foxglove.PoseInFrame"), ctx)
    phone = PhoneStatusChannel("phone", ctx) if flags & {"phone", "phonebare"} else None
    bare = "phonebare" in flags
    others = "others" in flags
    scan = fc.LaserScanChannel("/lidar/scan", context=ctx) if others else None
    color = fc.CompressedImageChannel("/lidar/color", context=ctx) if others else None
    depth = fc.RawImageChannel("/lidar/depth", context=ctx) if others else None
    server = foxglove.start_server(name="phone", host="127.0.0.1", port=0, context=ctx)
    stop, pose_off = threading.Event(), threading.Event()
    signal.signal(signal.SIGUSR1, lambda *_: pose_off.set())
    for sig in (signal.SIGINT, signal.SIGTERM):
        signal.signal(sig, lambda *_: stop.set())
    print(f"browser face: ws://127.0.0.1:{server.port}", flush=True)
    jpeg = io.BytesIO()
    Image.new("RGB", (8, 6), (200, 80, 40)).save(jpeg, format="JPEG")
    started, n = time.monotonic(), 0
    while not stop.is_set():
        ns = time.time_ns()
        imu.log(ImuSample("imu", n, ns, ACCEL, TURN, None if "nomag" in flags else FIELD, None if "noorient" in flags else quaternion(*RPY)))
        if n % 5 == 0 and "nopose" not in flags and not pose_off.is_set():
            pose.log(PoseSample("pose", n // 5, ns, transform(n / 5 * 0.1), "normal"))
        if others and time.monotonic() - started > 1.0:
            stamp = fm.Timestamp(sec=ns // 10**9, nsec=ns % 10**9)
            color.log(fm.CompressedImage(timestamp=stamp, frame_id="lidar_color", data=jpeg.getvalue(), format="jpeg"))
            depth.log(fm.RawImage(timestamp=stamp, frame_id="lidar_depth", width=8, height=6, encoding="16UC1", step=16, data=struct.pack("<48H", *([1000] * 48))))
            scan.log(fm.LaserScan(timestamp=stamp, frame_id="lidar_scan", start_angle=-math.pi, end_angle=math.pi, ranges=[2.0] * 36))
        if phone is not None and n % 25 == 0:
            phone.log({"type": "status", "seq": n // 25, "t_ns": ns, "thermal": "serious" if bare else "fair", "battery": None if bare else 0.5, "charging": None if bare else True,
                       "cpu_pct": 120.5, "streams": {"imu": {"rate_hz": 50.0, "drops": 0}, "pose": {"rate_hz": 9.5, "drops": 3}},
                       "tracking": "limited" if bare else "normal", "reason": "excessive_motion" if bare else None})
        n += 1
        stop.wait(0.02)
    server.stop()
    return 0


if __name__ == "__main__":
    sys.exit(main())
