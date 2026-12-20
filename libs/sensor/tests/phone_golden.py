"""The golden files of the phone wire (apps/phone/golden/): one message of each type and the control messages, packed by the Python codec (`outpost_sensor.phonewire`, the
reference) and written as bytes, with an `index.json` naming each and its decoded header. The app's Swift encoder is tested against these same bytes (RFC-0047 section 8).
Regenerate after a deliberate wire change: `cd libs/sensor && uv run python tests/phone_golden.py` (to a folder given as the argument, else apps/phone/golden). A test
(test_phone_golden.py) fails when the committed files differ from what the codec makes now.

Every value is fixed here, never read from a clock or a library, so the bytes only change when the wire does: even the JPEG is held as bytes (a 4 x 3 image Pillow once
made), because a different Pillow would otherwise change the files."""

import base64
import json
import sys
from pathlib import Path

from outpost_sensor import phonewire

GOLDEN = Path(__file__).resolve().parents[3] / "apps" / "phone" / "golden"
JPEG_4X3 = base64.b64decode(
    "/9j/4AAQSkZJRgABAQAAAQABAAD/2wBDABALDA4MChAODQ4SERATGCgaGBYWGDEjJR0oOjM9PDkzODdASFxOQERXRTc4UG1RV19iZ2hnPk1xeXBkeFxlZ2P/2wBDARESEhgVGC8aGi9jQjhCY2NjY2NjY2Nj"
    "Y2NjY2NjY2NjY2NjY2NjY2NjY2NjY2NjY2NjY2NjY2NjY2NjY2P/wAARCAADAAQDASIAAhEBAxEB/8QAHwAAAQUBAQEBAQEAAAAAAAAAAAECAwQFBgcICQoL/8QAtRAAAgEDAwIEAwUFBAQAAAF9AQID"
    "AAQRBRIhMUEGE1FhByJxFDKBkaEII0KxwRVS0fAkM2JyggkKFhcYGRolJicoKSo0NTY3ODk6Q0RFRkdISUpTVFVWV1hZWmNkZWZnaGlqc3R1dnd4eXqDhIWGh4iJipKTlJWWl5iZmqKjpKWmp6ipqrKztLW2t7i5usLDxMXG"
    "x8jJytLT1NXW19jZ2uHi4+Tl5ufo6erx8vP09fb3+Pn6/8QAHwEAAwEBAQEBAQEBAQAAAAAAAAECAwQFBgcICQoL/8QAtREAAgECBAQDBAcFBAQAAQJ3AAECAxEEBSExBhJBUQdhcRMiMoEIFEKRobHBCSMzUvAV"
    "YnLRChYkNOEl8RcYGRomJygpKjU2Nzg5OkNERUZHSElKU1RVVldYWVpjZGVmZ2hpanN0dXZ3eHl6goOEhYaHiImKkpOUlZaXmJmaoqOkpaanqKmqsrO0tba3uLm6wsPExcbHyMnK0tPU1dbX2Nna4uPk5ebn6Onq8vP09fb3"
    "+Pn6/9oADAMBAAIRAxEAPwC3Z6ZZfZ1/0ZKKKK5JVJ8z1ZFCrP2cfee3c//Z"
)
INTR = {"fx": 5.0, "fy": 5.0, "cx": 2.0, "cy": 1.5}
DEPTH = bytes(v for mm in (500, 510, 520, 0, 1000, 1010, 1020, 65535, 2000, 2010, 2020, 4) for v in (mm & 255, mm >> 8))  # 4 x 3, little-endian millimetres, a 0 and a 65535
IDENTITY = [1, 0, 0, 0, 0, 1, 0, 0, 0, 0, 1, 0, 0.25, -0.5, 1.5, 1]

# (file name, header, payload); `seq` and `t_ns` are what a phone would send as its second message of the type, so a seq other than 0 is covered
MESSAGES = [
    ("hello", {"type": "hello", "seq": 0, "t_ns": 1_000_000_000, "wire": 1, "platform": "ios", "model": "iPhone16,1", "os": "18.2", "app": "0.1.0",
               "streams": {"color": {"width": 640, "height": 480, "hz": 15}, "depth": {"width": 256, "height": 192, "hz": 30},
                           "depth_confidence": {"width": 256, "height": 192, "hz": 30}, "imu": {"hz": 100}, "pose": {"hz": 60}, "status": {"hz": 1}}}, b""),
    ("color", {"type": "color", "seq": 1, "t_ns": 1_033_000_000, "width": 4, "height": 3, **INTR}, JPEG_4X3),
    ("depth", {"type": "depth", "seq": 1, "t_ns": 1_033_000_001, "width": 4, "height": 3, **INTR}, DEPTH),
    ("depth_confidence", {"type": "depth_confidence", "seq": 1, "t_ns": 1_033_000_001, "width": 4, "height": 3}, bytes([0, 1, 2, 2, 1, 0, 0, 1, 2, 2, 1, 0])),
    ("imu", {"type": "imu", "seq": 1, "t_ns": 1_010_000_000, "accel_mps2": [0.5, -9.75, 0.25], "gyro_rps": [0.0, 0.125, -0.5], "mag_ut": [20.5, 5.0, -40.25],
             "attitude_q": [0.0, 0.0, 0.5, 0.875]}, b""),
    ("pose", {"type": "pose", "seq": 1, "t_ns": 1_016_000_000, "transform": IDENTITY, "tracking": "limited", "reason": "excessive_motion"}, b""),
    ("status", {"type": "status", "seq": 1, "t_ns": 2_000_000_000, "thermal": "fair", "battery": 0.75, "charging": False, "cpu_pct": 142.5,
                "streams": {"color": {"rate_hz": 14.5, "drops": 3}, "depth": {"rate_hz": 30.0, "drops": 0}, "imu": {"rate_hz": 100.0, "drops": 12}},
                "tracking": "limited", "reason": "excessive_motion"}, b""),
]
CONTROL = [
    ("control_start", {"start": ["color", "depth", "depth_confidence", "imu", "pose", "status"]}),
    ("control_stop", {"stop": ["color", "status"]}),
]


def _error() -> dict:
    # the reply a phone gives to a control message the codec refuses: the codec's own words, as the simulator sends them
    try:
        phonewire.control('{"start": ["gps"]}')
    except ValueError as e:
        return {"error": str(e)}
    raise AssertionError("the codec accepted a start of 'gps'")


def build() -> dict[str, bytes]:
    """File name to bytes, `index.json` included."""
    files: dict[str, bytes] = {}
    index = []
    for name, header, payload in MESSAGES:
        files[f"{name}.bin"] = phonewire.pack(header, payload)
        index.append({"file": f"{name}.bin", "kind": "binary", "direction": "phone_to_reader", "type": name, "header": header, "payload_bytes": len(payload)})
    for name, message in CONTROL:
        phonewire.control(json.dumps(message))
        files[f"{name}.json"] = json.dumps(message).encode()
        index.append({"file": f"{name}.json", "kind": "text", "direction": "reader_to_phone", "message": message})
    error = _error()
    files["error.json"] = json.dumps(error).encode()
    index.append({"file": "error.json", "kind": "text", "direction": "phone_to_reader", "message": error, "answers": {"start": ["gps"]}})
    files["index.json"] = (json.dumps({"wire": phonewire.WIRE, "files": index}, indent=2) + "\n").encode()
    return files


def write(folder: Path) -> None:
    folder.mkdir(parents=True, exist_ok=True)
    for old in [p for p in folder.iterdir() if p.suffix in (".bin", ".json")]:
        old.unlink()  # a file the codec no longer makes goes
    for name, data in build().items():
        (folder / name).write_bytes(data)


if __name__ == "__main__":
    write(Path(sys.argv[1]) if len(sys.argv) > 1 else GOLDEN)
