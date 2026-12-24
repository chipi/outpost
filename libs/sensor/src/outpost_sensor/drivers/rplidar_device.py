"""The RPLIDAR C1 over its USB serial port (pyserial): the protocol, and one `Device` that gives a full 360-degree revolution as one frame.

Where each protocol constant comes from. Slamtec's "RPLIDAR Interface Protocol" PDF for the C1 (download-en.slamtec.com, rplidar-c1-protocol) answered 403 to every
request made for this driver, so it was NOT read. The constants are Slamtec's own published source, read verbatim:
  SDK  = https://github.com/Slamtec/rplidar_sdk at 99478e5fb90de3b4a6db0080acacd373f8b36869 (sdk/include/sl_lidar_cmd.h, sl_lidar_protocol.h, sdk/src/sl_lidar_driver.cpp,
         sdk/src/dataunpacker/unpacker/handler_normalnode.cpp, sdk/src/arch/linux/net_serial.cpp)
  ROS  = https://github.com/Slamtec/rplidar_ros, branch ros2 (launch/rplidar_c1_launch.py, src/rplidar_node.cpp)
A line of those files is quoted beside each constant. The C1's own behaviour was not run: there is no C1 here (libs/sensor/CONTRACT.md, "The RPLIDAR C1").

The C1 sends no timestamps: a revolution's `device_ns` is the host's clock when the revolution's last node arrived (the current choice)."""

import errno
import logging
import math
import struct
import time

import numpy as np

try:
    import termios
except ImportError:  # Windows has none
    termios = None

from outpost_sensor.device import (
    SCAN_ENCODING,
    SCAN_ROWS,
    Device,
    DeviceError,
    Frame,
    Identity,
    Link,
    MakerFact,
    Setting,
    StreamMode,
    canonical_hash,
    with_maker_facts,
)

log = logging.getLogger("outpost_sensor")

# ---- the protocol
BAUD = 460800  # ROS launch/rplidar_c1_launch.py: "serial_baudrate = LaunchConfiguration('serial_baudrate', default='460800')"; SDK sl_lidar_driver.cpp _getNativeBaudRate: "case 4: //C series  return 460800;"
# 8 data bits, no parity, one stop bit, no flow control: SDK net_serial.cpp "options.c_cflag &= ~PARENB; //no checkbit", "&= ~CSTOPB; //1bit stop bit", "|= CS8; /* Select 8 data bits */"
CMD_SYNC = 0xA5  # sl_lidar_protocol.h: "#define SL_LIDAR_CMD_SYNC_BYTE              0xA5"
CMD_STOP = 0x25  # sl_lidar_cmd.h: "#define SL_LIDAR_CMD_STOP                   0x25" (under "Commands without payload and response")
CMD_SCAN = 0x20  # "#define SL_LIDAR_CMD_SCAN                   0x20"
CMD_GET_DEVICE_INFO = 0x50  # "#define SL_LIDAR_CMD_GET_DEVICE_INFO        0x50" (under "Commands without payload but have response")
CMD_GET_DEVICE_HEALTH = 0x52  # "#define SL_LIDAR_CMD_GET_DEVICE_HEALTH      0x52"
# a command with no payload is these two bytes: sl_lidar_cmd.h/sl_lidarprotocol_codec.cpp estimateLength: "size_t actualSize = 2; //1-byte's sync byte, 1-byte's cmd byte",
# and the size and checksum bytes only "if (message->cmd & RPLIDAR_CMDFLAG_HAS_PAYLOAD)"

ANS_SYNC1, ANS_SYNC2 = 0xA5, 0x5A  # "#define SL_LIDAR_ANS_SYNC_BYTE1             0xA5", "#define SL_LIDAR_ANS_SYNC_BYTE2             0x5A"
DESCRIPTOR_LEN = 7  # sl_lidar_ans_header_t, packed: u8 sync1, u8 sync2, u32 size_q30_subtype ("see _u32 size:30; _u32 subType:2;"), u8 type = 7 bytes
SIZE_MASK, SUBTYPE_SHIFT, PKT_LOOP = 0x3FFFFFFF, 30, 0x1  # "SL_LIDAR_ANS_HEADER_SIZE_MASK 0x3FFFFFFF", "SL_LIDAR_ANS_HEADER_SUBTYPE_SHIFT (30)", "SL_LIDAR_ANS_PKTFLAG_LOOP 0x1"
ANS_DEVINFO, ANS_DEVHEALTH, ANS_MEASUREMENT = 0x4, 0x6, 0x81  # "SL_LIDAR_ANS_TYPE_DEVINFO 0x4", "SL_LIDAR_ANS_TYPE_DEVHEALTH 0x6", "SL_LIDAR_ANS_TYPE_MEASUREMENT 0x81"
INFO_FORMAT = "<BHB16s"  # sl_lidar_response_device_info_t: u8 model; u16 firmware_version; u8 hardware_version; u8 serialnum[16] (packed, 20 bytes)
HEALTH_FORMAT = "<BH"  # sl_lidar_response_device_health_t: u8 status; u16 error_code (packed, 3 bytes)
STATUS_OK, STATUS_WARNING, STATUS_ERROR = 0x0, 0x1, 0x2  # "SL_LIDAR_STATUS_OK 0x0", "SL_LIDAR_STATUS_WARNING 0x1", "SL_LIDAR_STATUS_ERROR 0x2"
NODE_LEN = 5  # sl_lidar_response_measurement_node_t: u8 sync_quality; u16 angle_q6_checkbit; u16 distance_q2 (packed)
# node bytes, handler_normalnode.cpp: byte 0 "(current_data >> 1)... if ((tmp ^ current_data) & 0x1)" (the sync bit and its inverse differ), byte 1 "if (current_data & RPLIDAR_RESP_MEASUREMENT_CHECKBIT)"
# (the check bit is 1); quality "node->sync_quality >> RPLIDAR_RESP_MEASUREMENT_QUALITY_SHIFT" (shift 2: six bits, 0 to 63); the sync bit "sync_quality & RPLIDAR_RESP_MEASUREMENT_SYNCBIT" (bit 0,
# set on the first node of a revolution); angle sl_lidar_driver.cpp "(node.angle_q6_checkbit >> SL_LIDAR_RESP_MEASUREMENT_ANGLE_SHIFT) / 64.f" (shift 1, degrees); distance, ROS
# rplidar_node.cpp "(float)nodes[i].dist_mm_q2 / 4.0f / 1000" (quarter millimetres to metres), and "if (read_value == 0.0)" is a reading with no distance.
RESPONSE_TIMEOUT_S = 2.0  # SDK sl_lidar_driver.h: "DEFAULT_TIMEOUT = 2000"
STOP_SETTLE_S = 0.1  # SDK stop(): "ans = _sendCommandWithoutResponse(SL_LIDAR_CMD_STOP); ... delay(100);"
STALL_S = RESPONSE_TIMEOUT_S  # the current choice: a scan that sends nothing for as long as the SDK waits for an answer is a lost lidar

# ---- the choices the documents do not make (libs/sensor/CONTRACT.md, "The RPLIDAR C1": current choices)
BEAMS = 360  # the published grid: 1 degree a beam. The C1's 5000 samples a second at 10 revolutions a second are about 500 a revolution, so a steady scan fills every beam
NOMINAL_HZ = 10  # ROS rplidar_node.cpp: 'this->declare_parameter<float>("scan_frequency",10);' and "//default frequent is 10 hz". A mode's rate is not measured here; the reader's stats are
STREAM = "scan"
MAKER = "SLAMTEC"

# The sensor page's facts (sensors/lidar/sensor.json), with their quotes: a driver declares a value from a document only with a verbatim quote of it (device.MakerFact).
# tests/test_rplidar_driver.py checks these against the page, so the two cannot drift.
C1_PAGE = "https://www.slamtec.com/en/C1"
C1_SPEC_PAGE = "https://www.slamtec.com/en/c1/spec"
C1_FACTS = (
    MakerFact("scan.range_max_m", [12], C1_SPEC_PAGE, "White：0.05~12m (70% Reflectivity); Black：0.05~6m (10% Reflectivity)", "Spec page, table \"Measurement Performance\", row \"Distance Range\" (12 m is for a white target at 70 % reflectivity)"),
    MakerFact("scan.range_min_m", [0.05], C1_PAGE, "a low blind range of only 0.05 meters", "Overview"),
    MakerFact("scan.method", "time_of_flight", C1_PAGE, "fusion-type DTOF (Direct Time of Flight) laser scanner", "Overview"),
    MakerFact("scan.modes", ["Standard"], "https://github.com/Slamtec/rplidar_ros/blob/ros2/launch/rplidar_c1_launch.py",
              "scan_mode = LaunchConfiguration('scan_mode', default='Standard')", "launch/rplidar_c1_launch.py, branch ros2"),
)

# the vendor and product id of the USB-serial bridge Slamtec's own udev rule matches for an RPLIDAR (ROS scripts/rplidar.rules: 'KERNEL=="ttyUSB*", ATTRS{idVendor}=="10c4",
# ATTRS{idProduct}=="ea60", MODE:="0777", SYMLINK+="rplidar"'). It is Slamtec's rule for its RPLIDAR adapter, not a statement about the C1's own bridge; a port with these ids is a
# candidate, and what answers `get info` is the identity.
BRIDGE_VID, BRIDGE_PID = 0x10C4, 0xEA60


# What a page may say about how the port was found: the ids select a candidate, and only `get info` makes it a lidar
NAMED_NOTE = "its port was named, not found by USB ids: what it is, is what it answered to `get info`"


def candidate_note(usb: tuple[str, str]) -> str:
    return (f"found as a candidate because its USB-serial bridge has the ids {usb[0]}:{usb[1]}, the ids Slamtec's udev rule names for its RPLIDAR adapter: the ids are a filter, "
            "not an identity (another adapter may carry other ids, and these ids may sit on another device); what it is, is what it answered to `get info`")


def _serial():
    import serial

    return serial


def _port_errors() -> tuple:
    """What a port that is gone raises: the OS's error, pyserial's, and on POSIX termios's own (a flush of a hung-up tty), which is not an OSError."""
    return (OSError, _serial().SerialException) + ((termios.error,) if termios else ())


def candidate_ports() -> list[tuple[str, str | None, str | None]]:
    """(path, vid, pid) of each serial port with the bridge's ids: macOS /dev/cu.* and Linux /dev/ttyUSB*, as pyserial lists them. vid and pid are four hex digits."""
    from serial.tools import list_ports

    return [(p.device, f"{p.vid:04X}", f"{p.pid:04X}") for p in list_ports.comports() if p.vid == BRIDGE_VID and p.pid == BRIDGE_PID]


def command(cmd: int) -> bytes:
    return bytes((CMD_SYNC, cmd))


def parse_descriptor(raw: bytes, want_type: int, want_size: int, want_loop: bool, what: str) -> None:
    """Raise DeviceError unless `raw` is the response descriptor of `what`: the two sync bytes, then the size (30 bits) and the send mode (2 bits), then the type."""
    if len(raw) != DESCRIPTOR_LEN:
        raise DeviceError(f"{what}: the response descriptor is {DESCRIPTOR_LEN} bytes, got {len(raw)}: {raw.hex()}")
    if raw[0] != ANS_SYNC1 or raw[1] != ANS_SYNC2:
        raise DeviceError(f"{what}: the response descriptor starts {raw[:2].hex()}, not {ANS_SYNC1:02x}{ANS_SYNC2:02x}: {raw.hex()}")
    word, = struct.unpack("<I", raw[2:6])
    size, subtype, kind = word & SIZE_MASK, word >> SUBTYPE_SHIFT, raw[6]
    if (kind, size, subtype == PKT_LOOP) != (want_type, want_size, want_loop):
        raise DeviceError(f"{what}: the response descriptor says type {kind:#04x}, {size} bytes, send mode {subtype}; expected type {want_type:#04x}, {want_size} bytes, "
                          f"{'a continuous' if want_loop else 'a single'} answer: {raw.hex()}")


def parse_node(b: bytes) -> tuple[bool, int, float, float] | None:
    """(starts a revolution, quality 0 to 63, angle in degrees as the device gives it, distance in metres: 0 for no reading) from five bytes, or None when they are not a node."""
    if not (((b[0] >> 1) ^ b[0]) & 1 and b[1] & 1):
        return None
    angle = (b[1] | b[2] << 8) >> 1
    if angle >= 360 * 64:  # a 15-bit angle that is not a turn's: bytes out of step
        return None
    return bool(b[0] & 1), b[0] >> 2, angle / 64.0, (b[3] | b[4] << 8) / 4000.0


def ros_angle(device_deg: np.ndarray) -> np.ndarray:
    """The device's angle (degrees) as a REP-103 bearing (radians, counterclockwise about z, in [-pi, pi)): the bearing is pi minus the device's angle. That is the mapping in
    Slamtec's own ROS driver, which sets "scan_msg->angle_min =  M_PI - angle_min;" and "scan_msg->angle_max =  M_PI - angle_max;" (rplidar_node.cpp publish_scan). So the device's
    angles go clockwise, and its zero is behind x: a node at the device's 90 degrees is at +y (the left). Slamtec's datasheet figure of the C1's front was not read (403): the
    zero is Slamtec's driver's choice of frame, not a statement of where the C1's cable or marking is."""
    theta = math.pi - np.radians(device_deg)
    return (theta + math.pi) % (2 * math.pi) - math.pi


def rep117(distance_m: np.ndarray, minimum: float, maximum: float) -> np.ndarray:
    """Ranges with REP-117's special values: no distance (0) is NaN (invalid), nearer than `minimum` is -inf, beyond `maximum` is +inf."""
    out = distance_m.astype("<f4")
    out[distance_m > maximum] = np.inf
    out[(distance_m < minimum) & (distance_m > 0)] = -np.inf
    out[distance_m == 0] = np.nan
    return out


def bin_revolution(theta: np.ndarray, ranges: np.ndarray, quality: np.ndarray, beams: int = BEAMS) -> np.ndarray:
    """One revolution as the 2 x `beams` frame: beam i is the bearing -pi + i * 2 pi / beams, and a reading goes to the beam it is nearest. Of several in one beam the one
    nearest the beam's bearing is kept, a NaN only when it is alone; a beam with none is NaN with intensity 0. Row 0 is the range, row 1 the quality as given (0 to 63)."""
    step = 2 * math.pi / beams
    u = (theta + math.pi) / step
    idx = np.rint(u).astype(int) % beams
    away = np.abs(u - np.rint(u))
    order = np.lexsort((away, np.isnan(ranges), idx))
    first = order[np.r_[True, idx[order][1:] != idx[order][:-1]]]
    out = np.zeros((SCAN_ROWS, beams), dtype="<f4")
    out[0] = np.nan
    out[0, idx[first]] = ranges[first]
    out[1, idx[first]] = quality[first]
    return out


class RplidarDevice(Device):
    """One C1 on a serial port. Its `serial` is the port's path until the device is opened and then its own serial number (the 16 bytes of `get info`, in hex): the path is how
    a person names it and the number is what it is; `identity().serial` and `serial` agree once it is open."""

    def __init__(self, path: str, baud: int = BAUD, beams: int = BEAMS, maker_facts: tuple[MakerFact, ...] = C1_FACTS, usb: tuple[str, str] | None = None, candidate: bool = False):
        self.path, self.baud, self.beams, self.maker_facts = path, baud, beams, tuple(maker_facts)
        self.found_by = candidate_note(usb) if candidate and usb else NAMED_NOTE
        self.serial = path
        self._usb = usb
        self._ser = None
        self._info: tuple[int, int, int, str] | None = None  # model, firmware, hardware, serial number as hex
        self._health: tuple[int, int] | None = None
        self._scanning = False
        self._buf = bytearray()
        self._theta: list[float] = []
        self._dist: list[float] = []
        self._qual: list[int] = []
        self._collecting = False
        self._sequence = 0
        self._last_byte = 0.0
        self.skipped = 0  # bytes that were not a node, since the scan began

    # ---- the port
    def _fail(self, what: str, exc: BaseException) -> DeviceError:
        return DeviceError(f"the serial port {self.path} was lost while {what}: {type(exc).__name__}: {exc}")

    def _write(self, data: bytes, what: str) -> None:
        try:
            self._ser.write(data)
            self._ser.flush()
        except _port_errors() as exc:
            raise self._fail(what, exc) from None

    def _read_exact(self, n: int, what: str) -> bytes:
        deadline = time.monotonic() + RESPONSE_TIMEOUT_S
        out = bytearray()
        while len(out) < n:
            left = deadline - time.monotonic()
            if left <= 0:
                raise DeviceError(f"{what}: {len(out)} of {n} bytes arrived in {RESPONSE_TIMEOUT_S:g} s: {bytes(out).hex()}")
            try:
                self._ser.timeout = left
                out += self._ser.read(n - len(out))
            except _port_errors() as exc:
                raise self._fail(what, exc) from None
        return bytes(out)

    def _ask(self, cmd: int, want_type: int, size: int, what: str) -> bytes:
        self._write(command(cmd), what)
        parse_descriptor(self._read_exact(DESCRIPTOR_LEN, what), want_type, size, False, what)
        return self._read_exact(size, what)

    def _drain(self) -> None:
        try:
            self._ser.reset_input_buffer()
        except _port_errors() as exc:
            raise self._fail("clearing its input", exc) from None
        self._buf.clear()

    # ---- open and close
    def open(self) -> None:
        serial = _serial()
        try:
            self._ser = serial.Serial(self.path, self.baud, bytesize=8, parity="N", stopbits=1, timeout=0.1)
        except _port_errors() as exc:
            raise DeviceError(f"cannot open the serial port {self.path}: {exc}") from None
        try:
            self._write(command(CMD_STOP), "stopping a scan left running")
            time.sleep(STOP_SETTLE_S)
            self._drain()
            model, firmware, hardware, number = struct.unpack(INFO_FORMAT, self._ask(CMD_GET_DEVICE_INFO, ANS_DEVINFO, struct.calcsize(INFO_FORMAT), "get device info"))
            self._info = (model, firmware, hardware, number.hex().upper())
            status, code = struct.unpack(HEALTH_FORMAT, self._ask(CMD_GET_DEVICE_HEALTH, ANS_DEVHEALTH, struct.calcsize(HEALTH_FORMAT), "get device health"))
            self._health = (status, code)
            if status == STATUS_ERROR:
                raise DeviceError(f"the lidar reports its health as an error (error code {code:#06x}); it is not scanned")
            if status == STATUS_WARNING:
                log.warning("the lidar reports a health warning (error code %#06x)", code)
            if status not in (STATUS_OK, STATUS_WARNING, STATUS_ERROR):
                raise DeviceError(f"the lidar reports a health status {status:#04x}, which is none of ok, warning, error")
        except BaseException:
            self._release()
            raise
        self.serial = self._info[3]
        if self._usb is None:
            self._usb = self._find_usb()

    def _find_usb(self) -> tuple[str, str] | None:
        try:
            from serial.tools import list_ports

            for p in list_ports.comports():
                if p.device == self.path and p.vid is not None and p.pid is not None:
                    return f"{p.vid:04X}", f"{p.pid:04X}"
        except Exception:  # a platform that cannot list ports does not stop the device: the ids are optional in the identity
            log.debug("the USB ids of %s could not be listed", self.path, exc_info=True)
        return None

    def _release(self) -> None:
        ser, self._ser = self._ser, None
        if ser is not None:
            try:
                ser.close()
            except _port_errors():
                log.debug("closing %s failed", self.path, exc_info=True)

    def close(self) -> None:
        try:
            self.stop()
        except DeviceError:  # a port that is gone cannot be told to stop; the reader has the reason from the read that found it, and the close must still release it
            log.warning("the lidar on %s could not be told to stop (the port is gone)", self.path, exc_info=True)
        finally:
            self._release()

    # ---- what it is
    def identity(self) -> Identity:
        model, firmware, hardware, number = self._info
        vid, pid = self._usb or (None, None)
        # The SDK prints "Firmware Ver: %d.%02d" for firmware_version>>8 and &0xFF. The model is the byte as it is: Slamtec's SDK names a major id (the high nibble) 4 the C series
        # ("case 4: //C series") and no file read says which byte is the C1.
        return Identity(MAKER, f"RPLIDAR model {model:#04x}", number, f"{firmware >> 8}.{firmware & 0xFF:02d}", str(hardware), f"pyserial {_serial().__version__}", vid, pid)

    def link(self) -> Link:
        return Link(None, self.path, None, "usb-serial")  # a serial bridge does not say its USB speed, and pyserial does not ask

    def calibration(self) -> tuple[dict, str]:
        return {}, canonical_hash({})  # the protocol read has no calibration

    def streams(self) -> list[StreamMode]:
        return [StreamMode(STREAM, "scan2d", self.beams, SCAN_ROWS, NOMINAL_HZ, SCAN_ENCODING)]

    def _read_capabilities(self) -> dict:
        caps = {"identity.maker": MAKER, "identity.model": self.identity().model, "identity.serial": self._info[3], "identity.hardware_revision": str(self._info[2]),
                "link.port_path": self.path, "firmware.version": self.identity().firmware, "scan.intensity": True}
        if self._usb:
            caps["identity.usb_vid"], caps["identity.usb_pid"] = self._usb
        return caps

    def capabilities(self) -> dict:
        return with_maker_facts(self._read_capabilities(), self.maker_facts)[0]

    def capability_origins(self) -> dict:
        return with_maker_facts(self._read_capabilities(), self.maker_facts)[1]

    def settings(self) -> list[Setting]:
        return []  # the protocol read documents no setting of the C1's that this driver applies

    def _limits(self) -> tuple[float, float]:
        caps = self.capabilities()
        try:
            return float(caps["scan.range_min_m"][0]), float(caps["scan.range_max_m"][0])
        except (KeyError, IndexError, TypeError, ValueError):
            raise DeviceError("the driver has no range limits (scan.range_min_m, scan.range_max_m) to put REP-117's special values on") from None

    # ---- scanning
    def start(self, names: list[str], modes: dict[str, StreamMode] | None = None) -> None:
        if self._ser is None:
            raise DeviceError("device not open")
        for name in names:
            self.mode(name)
        if self._scanning:
            self._stop_scan()
        self._limits()
        self._drain()
        try:
            self._ser.dtr = False  # SDK setMotorSpeed, a device with no motor command: "serialChanel->setDTR(false)" is the motor on
        except OSError as exc:
            if exc.errno != errno.ENOTTY:  # a pty has no modem lines; a real port that refuses is a fault
                raise self._fail("starting the motor", exc) from None
        self._write(command(CMD_SCAN), "starting a scan")
        parse_descriptor(self._read_exact(DESCRIPTOR_LEN, "scan"), ANS_MEASUREMENT, NODE_LEN, True, "scan")
        self._theta, self._dist, self._qual, self._collecting, self._sequence, self.skipped = [], [], [], False, 0, 0
        self._scanning = True
        self._last_byte = time.monotonic()

    def _stop_scan(self) -> None:
        self._scanning = False
        self._write(command(CMD_STOP), "stopping the scan")
        time.sleep(STOP_SETTLE_S)
        self._drain()

    def stop(self) -> None:
        if self._ser is not None and self._scanning:
            self._stop_scan()
        self._scanning = False

    def _revolution(self) -> Frame:
        lo, hi = self._limits()
        theta, dist = ros_angle(np.array(self._theta)), np.array(self._dist)
        frame = Frame(STREAM, self._sequence, time.time_ns(), bin_revolution(theta, rep117(dist, lo, hi), np.array(self._qual, dtype="<f4"), self.beams), SCAN_ENCODING)
        self._sequence += 1
        return frame

    def _parse(self) -> Frame | None:
        """Take nodes off the buffer until a revolution is complete, which is the arrival of the next one's first node; the nodes before the first such are dropped."""
        buf = self._buf
        while len(buf) >= NODE_LEN:
            node = parse_node(buf[:NODE_LEN])
            if node is None:
                del buf[0]
                self.skipped += 1
                continue
            del buf[:NODE_LEN]
            start, quality, angle, distance = node
            done = None
            if start:
                if self._collecting and self._theta:
                    done = self._revolution()
                self._theta, self._dist, self._qual, self._collecting = [], [], [], True
            if self._collecting:
                self._theta.append(angle)
                self._dist.append(distance)
                self._qual.append(quality)
            if done is not None:
                return done
        return None

    def read(self, timeout: float) -> Frame | None:
        if not self._scanning:
            time.sleep(timeout)
            return None
        deadline = time.monotonic() + timeout
        while True:
            frame = self._parse()
            if frame is not None:
                return frame
            left = deadline - time.monotonic()
            if left <= 0:
                if time.monotonic() - self._last_byte > STALL_S:
                    raise DeviceError(f"the lidar on {self.path} sent nothing for {STALL_S:g} s while scanning")
                return None
            try:
                self._ser.timeout = left
                data = self._ser.read(max(1, self._ser.in_waiting))
            except _port_errors() as exc:
                raise self._fail("scanning", exc) from None
            if data:
                self._last_byte = time.monotonic()
                self._buf += data
