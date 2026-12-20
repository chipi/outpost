"""A fake RPLIDAR C1 on a pseudo-terminal (stdlib `pty`), speaking the protocol the driver speaks (drivers/rplidar_device.py cites Slamtec's source for each constant): `stop`
(A5 25, no answer), `get info` (A5 50), `get health` (A5 52) and `scan` (A5 20), the last answered with the descriptor of a continuous answer and then five-byte nodes, the first of
each revolution with the sync bit set. What it sends is a known room in the sensor's REP-103 frame (`Scene`), turned into the device's angles by Slamtec's own mapping (a device
angle a is the bearing pi - a), so a test can tell a driver that mirrors or rotates the scan from one that does not.

TEST DATA: the model byte, the firmware, the hardware and the serial number are made up. Run as a program (`fake_c1.py`) it prints `pty: /dev/pts/N` and serves until SIGTERM."""

import math
import os
import pty
import select
import signal
import struct
import sys
import threading
import time

from scan_scene import Scene

NODES_PER_REVOLUTION = 500  # 5000 samples a second at 10 revolutions a second: the C1 page's sampling frequency over the ROS driver's default rate
MODEL, FIRMWARE, HARDWARE = 0x41, 0x0102, 18
SERIAL = bytes(range(0xA0, 0xB0))
QUALITY = 47


def descriptor(kind: int, size: int, loop: bool = False) -> bytes:
    return bytes((0xA5, 0x5A)) + struct.pack("<I", size | (1 << 30 if loop else 0)) + bytes((kind,))


def node(start: bool, quality: int, device_deg: float, distance_m: float) -> bytes:
    angle_q6 = round(device_deg * 64) & 0x7FFF
    dist_q2 = min(0xFFFF, round(distance_m * 4000))
    return bytes(((quality << 2) | (1 if start else 2), ((angle_q6 << 1) | 1) & 0xFF, ((angle_q6 << 1) | 1) >> 8, dist_q2 & 0xFF, dist_q2 >> 8))


class FakeC1:
    def __init__(self, scene: Scene | None = None, hz: float | None = None, nodes: int = NODES_PER_REVOLUTION, health: int = 0, bad_info: bool = False,
                 scan_type: int = 0x81, junk_every: int = 0, silent_after: int | None = None):
        self.scene, self.hz, self.nodes, self.health, self.bad_info = scene or Scene(), hz, nodes, health, bad_info
        self.scan_type, self.junk_every, self.silent_after = scan_type, junk_every, silent_after
        self.master, slave = pty.openpty()
        os.set_blocking(self.master, False)  # a thread blocked in a read or a write on the master would keep it open past `close`, and the driver would see no hang-up
        self.path = os.ttyname(slave)
        self._slave = slave  # kept open: closing the last slave end would make the master read fail before the driver opened it
        self.commands: list[int] = []
        self.revolutions = 0
        self._scanning = threading.Event()
        self._closed = threading.Event()
        self._lock = threading.Lock()
        self._threads = [threading.Thread(target=self._commands, name="fake-c1-commands", daemon=True), threading.Thread(target=self._stream, name="fake-c1-scan", daemon=True)]
        for t in self._threads:
            t.start()

    def _send(self, data: bytes) -> None:
        with self._lock:
            view = memoryview(data)
            while view and not self._closed.is_set():
                try:
                    view = view[os.write(self.master, view):]
                except BlockingIOError:
                    select.select([], [self.master], [], 0.05)

    def _commands(self) -> None:
        buf = b""
        while not self._closed.is_set():
            if not select.select([self.master], [], [], 0.05)[0]:
                continue
            try:
                buf += os.read(self.master, 64)
            except BlockingIOError:
                continue
            except OSError:
                return
            while len(buf) >= 2:
                if buf[0] != 0xA5:
                    buf = buf[1:]
                    continue
                cmd, buf = buf[1], buf[2:]
                self.commands.append(cmd)
                if cmd == 0x25:
                    self._scanning.clear()
                elif cmd == 0x50:
                    head = descriptor(0x4, 20)
                    self._send((bytes((0xA4,)) + head[1:] if self.bad_info else head) + struct.pack("<BHB16s", MODEL, FIRMWARE, HARDWARE, SERIAL))
                elif cmd == 0x52:
                    self._send(descriptor(0x6, 3) + struct.pack("<BH", self.health, 0x1234 if self.health else 0))
                elif cmd == 0x20:
                    self._send(descriptor(self.scan_type, 5, loop=True))
                    self.revolutions = 0
                    self._scanning.set()

    def _revolution(self) -> bytes:
        out = bytearray()
        for k in range(self.nodes):
            deg = 360.0 * k / self.nodes
            out += node(k == 0, QUALITY, deg, self.scene.range_at(math.pi - math.radians(deg)))
        if self.junk_every and self.revolutions % self.junk_every == self.junk_every - 1:
            out[1000:1000] = b"\x00\xff\x00"  # three bytes that are no node, in the middle of a revolution: the driver must find its way back
        return bytes(out)

    def _stream(self) -> None:
        while not self._closed.is_set():
            if not self._scanning.wait(0.05):
                continue
            if self.silent_after is not None and self.revolutions >= self.silent_after:
                time.sleep(0.05)
                continue
            began = time.monotonic()
            try:
                self._send(self._revolution())
            except OSError:
                return
            self.revolutions += 1
            time.sleep(max(0.0, (1 / self.hz if self.hz else 0.01) - (time.monotonic() - began)))

    def vanish(self) -> None:
        """The cable is pulled: the master end closes, and the driver's next read or write finds the port gone."""
        self.close()

    def close(self) -> None:
        self._closed.set()
        self._scanning.set()
        for t in self._threads:
            t.join(2)
        for fd in (self.master, self._slave):
            try:
                os.close(fd)
            except OSError:
                pass


def main() -> int:
    hz = float(sys.argv[1]) if len(sys.argv) > 1 else 10.0
    fake = FakeC1(hz=hz)
    stop = threading.Event()
    for sig in (signal.SIGINT, signal.SIGTERM):
        signal.signal(sig, lambda *_: stop.set())
    print(f"pty: {fake.path}", flush=True)
    stop.wait()
    fake.close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
