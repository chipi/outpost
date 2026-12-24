"""The RPLIDAR C1 driver, with no lidar: a fake C1 on a pseudo-terminal (tests/fake_c1.py) speaks the protocol the driver cites Slamtec's source for. What this checks is the driver
against that fake, which is only as right as the reading of Slamtec's source that wrote both: no C1 has been run (libs/sensor/CONTRACT.md, "The RPLIDAR C1")."""

import contextlib
import io
import json
import math
import os
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

import numpy as np
from mcap.reader import make_reader

sys.path.insert(0, str(Path(__file__).resolve().parent))
from fake_c1 import MODEL, SERIAL, FakeC1, descriptor, node
from scan_scene import Scene  # noqa: E402
from helpers import FoxgloveClient, decode_laser_scan  # noqa: E402

from outpost_sensor import cli, conformance, registry
from outpost_sensor.conformance import DriverConformance
from outpost_sensor.device import SCAN_ENCODING, DeviceError
from outpost_sensor.drivers import rplidar_device as rd
from outpost_sensor.drivers.rplidar import RplidarDriver
from outpost_sensor.reader import Reader

REPO = Path(__file__).resolve().parents[3]
BEAMS = rd.BEAMS


def beam(bearing_deg: float) -> int:
    """The beam of a REP-103 bearing: beam i is -pi + i * 2 pi / BEAMS."""
    return round((math.radians(bearing_deg) + math.pi) / (2 * math.pi / BEAMS)) % BEAMS


class FakeCase(unittest.TestCase):
    def fake(self, **kw) -> FakeC1:
        f = FakeC1(**kw)
        self.addCleanup(f.close)
        return f

    def device(self, fake: FakeC1, **kw) -> rd.RplidarDevice:
        d = rd.RplidarDevice(fake.path, **kw)
        self.addCleanup(d.close)
        return d

    def revolutions(self, d: rd.RplidarDevice, n: int, timeout: float = 5.0) -> list:
        d.start(["scan"])
        out, deadline = [], time.monotonic() + timeout
        while len(out) < n:
            self.assertLess(time.monotonic(), deadline, f"{len(out)} of {n} revolutions")
            f = d.read(0.2)
            if f is not None:
                out.append(f)
        return out


class TestTheProtocolPieces(unittest.TestCase):
    def test_a_descriptor_is_checked_for_its_sync_bytes_type_size_and_send_mode(self):
        good = descriptor(0x81, 5, loop=True)
        self.assertEqual(good.hex(), "a55a0500004081")  # size 5, send mode 1 in the top two bits, type 0x81
        rd.parse_descriptor(good, 0x81, 5, True, "scan")
        for label, raw, text in (
            ("a wrong first sync byte", b"\xa4" + good[1:], "starts a45a"),
            ("a wrong second sync byte", good[:1] + b"\x5b" + good[2:], "starts a55b"),
            ("another type", descriptor(0x82, 5, loop=True), "type 0x82"),
            ("another size", descriptor(0x81, 84, loop=True), "84 bytes"),
            ("a single answer where a continuous one was asked", descriptor(0x81, 5), "send mode 0"),
            ("six bytes", good[:6], "7 bytes"),
        ):
            with self.subTest(label), self.assertRaisesRegex(DeviceError, text):
                rd.parse_descriptor(raw, 0x81, 5, True, "scan")

    def test_a_node_is_five_bytes_with_the_sync_pair_and_the_check_bit(self):
        self.assertEqual(rd.parse_node(node(True, 47, 90.0, 0.8)), (True, 47, 90.0, 0.8))
        self.assertEqual(rd.parse_node(node(False, 0, 359.984375, 12.0)), (False, 0, 359.984375, 12.0))
        good = node(True, 47, 90.0, 0.8)
        self.assertIsNone(rd.parse_node(bytes((good[0] | 3,)) + good[1:]), "the sync bit and its inverse are both set")
        self.assertIsNone(rd.parse_node(good[:1] + bytes((good[1] & 0xFE,)) + good[2:]), "the check bit is clear")
        self.assertIsNone(rd.parse_node(good[:1] + bytes((0xFF, 0xFF)) + good[3:]), "an angle of more than a turn")

    def test_the_devices_clockwise_angle_is_a_rep103_bearing_with_its_90_degrees_to_the_left(self):
        bearings = np.degrees(rd.ros_angle(np.array([0.0, 90.0, 180.0, 270.0, 359.0])))
        np.testing.assert_allclose(bearings, [-180.0, 90.0, 0.0, -90.0, -179.0], atol=1e-9)
        x, y = math.cos(rd.ros_angle(np.array([90.0]))[0]), math.sin(rd.ros_angle(np.array([90.0]))[0])
        self.assertAlmostEqual(x, 0.0, places=9)
        self.assertGreater(y, 0.99)  # +y is the left (REP-103); clockwise from the device's zero reaches it first

    def test_special_values_follow_rep117(self):
        out = rd.rep117(np.array([0.0, 0.03, 0.05, 1.0, 12.0, 12.5]), 0.05, 12.0)
        self.assertTrue(np.isnan(out[0]))  # no distance: invalid
        self.assertEqual(out[1], -np.inf)  # nearer than the minimum
        self.assertEqual(list(out[2:5]), [np.float32(0.05), 1.0, 12.0])  # the limits themselves are readings
        self.assertEqual(out[5], np.inf)  # beyond the maximum

    def test_the_limits_come_from_the_page_not_from_the_driver(self):
        page = json.loads((REPO / "sensors" / "lidar" / "sensor.json").read_text())["facts"]
        facts = {f.term: f for f in rd.C1_FACTS}
        for term, fact in (("scan.range_max_m", "range_max_m"), ("scan.range_min_m", "blind_range_m")):
            self.assertEqual(facts[term].value, [page[fact]["value"]])
            self.assertEqual(facts[term].quote, page[fact]["quote"])
            self.assertEqual(facts[term].url, page[fact]["source"])
        self.assertEqual(facts["scan.method"].quote, page["ranging_method"]["quote"])

    def test_a_beam_keeps_the_reading_nearest_its_bearing_and_a_nan_only_when_alone(self):
        step = 2 * math.pi / BEAMS
        centre = -math.pi + 10 * step  # beam 10
        theta = np.array([centre + 0.4 * step, centre - 0.1 * step, centre + 0.45 * step])
        out = rd.bin_revolution(theta, np.array([1.0, 2.0, np.nan]), np.array([5.0, 6.0, 7.0]))
        self.assertEqual((out[0, 10], out[1, 10]), (2.0, 6.0))
        alone = rd.bin_revolution(np.array([centre]), np.array([np.nan]), np.array([9.0]))
        self.assertTrue(np.isnan(alone[0, 10]))
        self.assertTrue(np.isnan(alone[0, 11]) and alone[1, 11] == 0)  # a beam with no reading: NaN, intensity 0
        bad = rd.bin_revolution(np.array([centre, centre + 0.1 * step]), np.array([np.nan, 3.0]), np.array([1.0, 2.0]))
        self.assertEqual(bad[0, 10], 3.0)  # the valid reading beats the nearer NaN
        wrap = rd.bin_revolution(np.array([math.pi - 0.1 * step]), np.array([4.0]), np.array([3.0]))
        self.assertEqual(wrap[0, 0], 4.0)  # a bearing just under +pi is the beam at -pi: the same direction


class TestTheDeviceAgainstTheFake(FakeCase):
    def test_open_reads_the_stop_info_and_health_and_the_serial_becomes_the_devices_own(self):
        fake = self.fake()
        d = self.device(fake)
        self.assertEqual(d.serial, fake.path)
        d.open()
        self.assertEqual(fake.commands, [0x25, 0x50, 0x52])  # stop, get info, get health, and no scan yet
        ident = d.identity()
        self.assertEqual((ident.maker, ident.serial, ident.firmware, ident.hardware_revision), ("SLAMTEC", SERIAL.hex().upper(), "1.02", "18"))
        self.assertEqual(ident.model, f"RPLIDAR model {MODEL:#04x}")
        self.assertEqual(d.serial, ident.serial)
        self.assertEqual(d.link().port_path, fake.path)
        self.assertEqual((d.link().kind, d.link().address), ("usb-serial", None))
        self.assertEqual(d.calibration()[0], {})

    def test_the_declaration_takes_the_limits_from_the_pages_quotes_and_says_so(self):
        fake = self.fake()
        d = self.device(fake)
        d.open()
        caps, origins = d.capabilities(), d.capability_origins()
        self.assertEqual((caps["scan.range_min_m"], caps["scan.range_max_m"]), ([0.05], [12]))
        self.assertEqual(origins["scan.range_max_m"]["quote"], "White：0.05~12m (70% Reflectivity); Black：0.05~6m (10% Reflectivity)")
        self.assertEqual(origins["identity.serial"], "device")
        self.assertNotIn("scan.zero_angle", caps)  # not read from any document: left out, never guessed
        self.assertNotIn("scan.direction", caps)
        self.assertEqual(d.settings(), [])
        self.assertEqual([m.to_dict() for m in d.streams()], [{"name": "scan", "kind": "scan2d", "width": BEAMS, "height": 2, "fps": 10, "encoding": SCAN_ENCODING, "image": None}])

    def test_a_revolution_is_one_frame_in_rep103_with_rep117s_special_values(self):
        fake = self.fake()
        d = self.device(fake)
        d.open()
        frames = self.revolutions(d, 3)
        self.assertEqual([f.sequence for f in frames], [0, 1, 2])
        self.assertEqual({f.data.shape for f in frames}, {(2, BEAMS)})
        r, q = frames[1].data
        self.assertEqual(r.dtype, np.dtype("<f4"))
        self.assertAlmostEqual(float(r[beam(90)]), Scene.LEFT_BLOCK, places=3)  # the device's 90 degrees... is the bearing +90: the block on the left
        self.assertEqual(float(r[beam(45)]), Scene.WALL)
        self.assertEqual(float(r[beam(-45)]), Scene.WALL)
        self.assertEqual(r[beam(0)], -np.inf)  # 0.03 m: inside the 0.05 m blind range
        self.assertEqual(r[beam(-90)], np.inf)  # 13 m: beyond 12 m
        self.assertTrue(np.isnan(r[beam(180)]))  # a distance of 0: no reading
        self.assertEqual(set(q[~np.isnan(r)]), {47.0})  # the node's six-bit quality as it came
        self.assertIn(int(np.isnan(r).sum()), range(2, 6))  # the rear's beams (4 degrees wide) and no beam without a reading: 500 nodes fill 360 beams
        self.assertTrue(frames[0].device_ns < frames[1].device_ns < frames[2].device_ns)
        self.assertAlmostEqual(frames[2].device_ns / 1e9, time.time(), delta=60)  # the host's clock, the C1 sending none

    def test_a_scan_of_few_nodes_still_gives_a_frame_with_the_beams_it_has_no_node_for_nan(self):
        fake = self.fake(nodes=100)  # 3.6 degrees apart: most beams have no reading
        d = self.device(fake)
        d.open()
        r = self.revolutions(d, 2)[1].data[0]
        self.assertGreater(int(np.isnan(r).sum()), BEAMS // 2)
        self.assertAlmostEqual(float(r[beam(90)]), Scene.LEFT_BLOCK, places=3)

    def test_bytes_that_are_no_node_are_skipped_and_counted_and_the_scan_goes_on(self):
        fake = self.fake(junk_every=2)
        d = self.device(fake)
        d.open()
        frames = self.revolutions(d, 6)
        self.assertGreater(d.skipped, 0)
        for f in frames[1:]:
            self.assertAlmostEqual(float(f.data[0][beam(90)]), Scene.LEFT_BLOCK, places=3)

    def test_stop_ends_the_scan_and_the_device_starts_again_from_zero(self):
        fake = self.fake()
        d = self.device(fake)
        d.open()
        self.revolutions(d, 2)
        d.stop()
        self.assertEqual(fake.commands[-1], 0x25)
        self.assertIsNone(d.read(0.2))
        frames = self.revolutions(d, 1)
        self.assertEqual(frames[0].sequence, 0)

    def test_close_stops_the_scan_and_releases_the_port(self):
        fake = self.fake()
        d = self.device(fake)
        d.open()
        self.revolutions(d, 1)
        d.close()
        self.assertEqual(fake.commands[-1], 0x25)
        self.assertIsNone(d._ser)
        with self.assertRaisesRegex(DeviceError, "not open"):
            d.start(["scan"])

    def test_a_stream_the_device_does_not_have_is_refused(self):
        fake = self.fake()
        d = self.device(fake)
        d.open()
        with self.assertRaisesRegex(DeviceError, "no stream 'depth'"):
            d.start(["depth"])


class TestWhatIsRefused(FakeCase):
    def test_a_get_info_answer_with_a_bad_descriptor_is_refused_and_the_port_released(self):
        d = self.device(self.fake(bad_info=True))
        with self.assertRaisesRegex(DeviceError, r"get device info: the response descriptor starts a45a"):
            d.open()
        self.assertIsNone(d._ser)

    def test_a_scan_answered_with_another_type_is_refused(self):
        d = self.device(self.fake(scan_type=0x82))  # an express scan's capsules, which this driver does not read
        d.open()
        with self.assertRaisesRegex(DeviceError, "scan: the response descriptor says type 0x82"):
            d.start(["scan"])

    def test_a_health_error_is_refused_with_its_code(self):
        d = self.device(self.fake(health=2))
        with self.assertRaisesRegex(DeviceError, r"health as an error \(error code 0x1234\)"):
            d.open()
        self.assertIsNone(d._ser)

    def test_a_health_warning_is_not_a_refusal(self):
        d = self.device(self.fake(health=1))
        with self.assertLogs("outpost_sensor", "WARNING"):
            d.open()
        self.assertEqual(len(self.revolutions(d, 1)), 1)

    def test_a_port_that_cannot_be_opened_says_which(self):
        with self.assertRaisesRegex(DeviceError, "cannot open the serial port /dev/does-not-exist"):
            rd.RplidarDevice("/dev/does-not-exist").open()

    def test_a_lidar_that_does_not_answer_is_refused_after_the_timeout(self):
        fake = self.fake()
        d = self.device(fake)
        with mock.patch.object(rd, "RESPONSE_TIMEOUT_S", 0.3), mock.patch.object(fake, "_send", lambda data: None):
            with self.assertRaisesRegex(DeviceError, r"get device info: 0 of 7 bytes arrived in 0\.3 s"):
                d.open()


class TestALostLidar(FakeCase):
    def test_a_vanished_port_is_a_device_error_with_the_port_and_the_reason(self):
        fake = self.fake()
        d = self.device(fake)
        d.open()
        self.revolutions(d, 2)
        fake.vanish()
        with self.assertRaisesRegex(DeviceError, rf"the serial port {fake.path} was lost while scanning: SerialException"):
            for _ in range(50):
                d.read(0.1)

    def test_a_scan_that_goes_silent_is_a_device_error(self):
        fake = self.fake(silent_after=2)
        d = self.device(fake)
        d.open()
        d.start(["scan"])
        with mock.patch.object(rd, "STALL_S", 0.4):
            with self.assertRaisesRegex(DeviceError, r"sent nothing for 0\.4 s while scanning"):
                for _ in range(100):
                    d.read(0.1)

    def test_closing_a_vanished_port_does_not_raise(self):
        fake = self.fake()
        d = self.device(fake)
        d.open()
        self.revolutions(d, 1)
        fake.vanish()
        with self.assertLogs("outpost_sensor", "WARNING"):
            d.close()
        self.assertIsNone(d._ser)


class TestFindingIt(FakeCase):
    def test_serial_is_a_port_path_and_names_the_lidar_when_the_listing_has_none_like_it(self):
        fake = self.fake()
        found = registry.find("rplidar", fake.path)
        self.assertIsInstance(found, rd.RplidarDevice)
        self.assertEqual(found.path, fake.path)
        with self.assertRaisesRegex(registry.DriverUnavailable, "not a serial port path"):
            registry.find("rplidar", "A0A1")  # a serial number is not a path

    def test_list_finds_ports_by_the_bridges_ids_and_no_other(self):
        ports = [mock.Mock(device="/dev/ttyUSB0", vid=0x10C4, pid=0xEA60), mock.Mock(device="/dev/ttyUSB1", vid=0x0403, pid=0x6001), mock.Mock(device="/dev/ttyS0", vid=None, pid=None)]
        with mock.patch("serial.tools.list_ports.comports", return_value=ports):
            self.assertEqual(rd.candidate_ports(), [("/dev/ttyUSB0", "10C4", "EA60")])
            found = RplidarDriver().detect()
        self.assertEqual([(d.path, d.serial) for d in found], [("/dev/ttyUSB0", "/dev/ttyUSB0")])
        self.assertEqual(found[0]._usb, ("10C4", "EA60"))
        self.assertIn("10C4:EA60", found[0].found_by)
        self.assertIn("a filter, not an identity", found[0].found_by)

    def test_a_named_port_says_it_was_named_and_not_found_by_ids(self):
        d = rd.RplidarDevice("/dev/ttyUSB9")
        self.assertEqual(d.found_by, rd.NAMED_NOTE)
        self.assertIn("named, not found by USB ids", d.found_by)

    def test_the_driver_is_registered_and_declares_scan2d_only(self):
        entry = registry.discover()["rplidar"]
        self.assertTrue(entry.usable, entry.line())
        self.assertEqual(entry.driver.kinds, ("scan2d",))
        self.assertTrue(RplidarDriver.hardware)  # `list` looks for it


class TestTheKit(DriverConformance, FakeCase):
    """The driver conformance kit (CONTRACT.md) against the fake C1."""

    driver = RplidarDriver()

    def make_device(self):
        return rd.RplidarDevice(self.fake(hz=20.0).path)

    def test_the_check_report_names_the_c1s_range_limits_and_keeps_no_serial(self):
        fake = self.fake(hz=20.0)
        report = Path(tempfile.mkdtemp(prefix="rplidar-report-", dir=os.environ.get("TMPDIR")))
        self.addCleanup(lambda: __import__("shutil").rmtree(report, ignore_errors=True))
        with contextlib.redirect_stdout(io.StringIO()):
            rc = cli.main(["check", "--device", "rplidar", "--serial", fake.path, "--frames", "3", "--report", str(report / "r.json")])
        self.assertEqual(rc, 0)
        doc = json.loads((report / "r.json").read_text())
        caps = doc["capabilities"]
        value = lambda t: caps[t]["value"] if isinstance(caps[t], dict) else caps[t]  # noqa: E731
        self.assertEqual((doc["pass"], doc["serial"], doc["driver"]["name"]), (True, "serial removed", "rplidar"))
        self.assertEqual((value("scan.range_max_m"), value("scan.range_min_m")), ([12], [0.05]))
        self.assertEqual(doc["device"]["model"], f"RPLIDAR model {MODEL:#04x}")
        self.assertNotIn(SERIAL.hex().upper(), json.dumps(doc))

    def test_the_check_command_passes_and_prints_its_summary(self):
        fake = self.fake(hz=20.0)
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            rc = cli.main(["check", "--device", "rplidar", "--serial", fake.path, "--frames", "3"])
        text = out.getvalue()
        self.assertEqual(rc, 0, text)
        lines = text.splitlines()
        self.assertRegex(lines[-1], r"^CHECK rplidar: \d+ passed, 0 failed$")
        self.assertNotIn("FAIL", text)

    def test_a_scan_with_a_range_outside_the_limits_fails_the_kit(self):
        fake = self.fake(hz=20.0)

        class Wide(rd.RplidarDevice):
            def _revolution(self):
                f = super()._revolution()
                f.data[0, 3] = 40.0  # a finite 40 m on a 12 m lidar: it should have been +inf
                return f

        run = conformance.run_device_checks(Wide(fake.path), self.driver, frames=3)
        self.assertEqual([r.name for r in run.failed], ["stream scan: ranges are inside the limits or REP-117's +inf, -inf, NaN; intensities are finite"])


class TestTheReaderPublishesAndRecordsIt(FakeCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="rplidar-", dir=os.environ.get("TMPDIR")))
        self.addCleanup(lambda: __import__("shutil").rmtree(self.tmp, ignore_errors=True))
        self.fake_c1 = self.fake(hz=20.0)
        self.reader = Reader(rd.RplidarDevice(self.fake_c1.path), "lidar", 0, recordings=self.tmp)
        self.addCleanup(self.reader.close)

    def test_the_scan_channel_is_a_laserscan_with_the_range_limits_in_its_metadata(self):
        ws = FoxgloveClient(self.reader.ws_port)
        self.addCleanup(ws.close)
        ws.subscribe("/lidar/scan", "/lidar/stats")
        by_topic = {c["topic"]: c for c in ws.channels.values()}
        self.assertEqual(by_topic["/lidar/scan"]["schemaName"], "foxglove.LaserScan")
        self.assertEqual(by_topic["/lidar/scan"]["metadata"], {"scan.range_min_m": "0.05", "scan.range_max_m": "12.0"})
        self.reader.start_streams(["scan"])
        scans = []
        while len(scans) < 3:
            kind, *rest = ws.next(5.0)
            if kind == "data" and rest[0] == "/lidar/scan":
                scans.append(decode_laser_scan(rest[2]))
        m = scans[-1]
        self.assertEqual(m["frame_id"], "lidar_scan")
        self.assertAlmostEqual(m["start_angle"], -math.pi)
        self.assertAlmostEqual(m["end_angle"], math.pi - 2 * math.pi / BEAMS)
        self.assertEqual((len(m["ranges"]), len(m["intensities"])), (BEAMS, BEAMS))
        self.assertAlmostEqual(m["ranges"][beam(90)], Scene.LEFT_BLOCK, places=3)
        self.assertEqual(m["ranges"][beam(0)], -math.inf)
        self.assertEqual(m["ranges"][beam(-90)], math.inf)
        self.assertTrue(math.isnan(m["ranges"][beam(180)]))
        self.assertTrue(m["has_pose"])

    def test_the_control_seam_lists_the_lidar_with_how_it_was_found_and_a_calibration_that_is_empty(self):
        from outpost_sensor.control import ControlServer
        from helpers import Rpc

        server = ControlServer(self.reader, 0)
        self.addCleanup(server.close)
        c = Rpc(server.port)
        self.addCleanup(c.sock.close)
        listed = c.call("devices.list")["result"][0]
        self.assertEqual(listed["found_by"], rd.NAMED_NOTE)
        self.assertEqual(listed["identity"]["model"], f"RPLIDAR model {MODEL:#04x}")
        cal = c.call("calibration.read")["result"]
        self.assertEqual(cal["calibration"], {})  # the protocol read has no calibration: the Workshop's stale check says so, and does not compare a hash of nothing

    def test_a_recording_keeps_the_scans_and_their_limits(self):
        self.reader.start_streams(["scan"])
        status = self.reader.recorder.start(["scan"], decimate_hz=0, note="a room")
        deadline = time.monotonic() + 5
        while self.reader.recorder.status().get("frames", {}).get("scan", 0) < 5:
            self.assertLess(time.monotonic(), deadline)
            time.sleep(0.05)
        self.reader.recorder.stop()
        (path,) = self.tmp.glob("lidar-*.mcap")
        with open(path, "rb") as f:
            r = make_reader(f)
            summary = r.get_summary()
            schemas = {c.topic: summary.schemas[c.schema_id].name for c in summary.channels.values()}
            meta = {c.topic: dict(c.metadata) for c in summary.channels.values()}
            head = {m.name: m.metadata for m in r.iter_metadata()}["outpost.recording"]
            scans = [decode_laser_scan(m.data) for _, ch, m in r.iter_messages() if ch.topic == "/lidar/scan"]
        self.assertEqual(schemas["/lidar/scan"], "foxglove.LaserScan")
        self.assertEqual(meta["/lidar/scan"], {"scan.range_min_m": "0.05", "scan.range_max_m": "12.0"})
        self.assertGreaterEqual(len(scans), 5)
        self.assertEqual(json.loads(head["streams"]), ["scan"])
        self.assertEqual(json.loads(head["capabilities"])["scan.range_max_m"], [12])
        self.assertEqual(json.loads(head["capability_origins"])["scan.range_max_m"]["url"], "https://www.slamtec.com/en/c1/spec")
        self.assertEqual(head["unit.serial"], SERIAL.hex().upper())
        self.assertAlmostEqual(scans[0]["ranges"][beam(90)], Scene.LEFT_BLOCK, places=3)
        self.assertEqual(status["recording"], True)

    def test_a_lidar_whose_port_vanishes_stops_the_stream_with_a_reason(self):
        self.reader.start_streams(["scan"])
        deadline = time.monotonic() + 5
        while self.reader.latest_frame("scan") is None:
            self.assertLess(time.monotonic(), deadline)
            time.sleep(0.02)
        self.fake_c1.vanish()
        while self.reader.fault is None:
            self.assertLess(time.monotonic(), deadline + 5, "the reader never reported the fault")
            time.sleep(0.02)
        self.assertRegex(self.reader.fault["reason"], rf"^DeviceError: the serial port {self.fake_c1.path} was lost while scanning")
        self.assertEqual(self.reader.active(), [])
        self.assertEqual(self.reader.stats_message()["fault"]["reason"], self.reader.fault["reason"])


if __name__ == "__main__":
    unittest.main()
