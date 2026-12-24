"""The `lego` driver (ADR-0042's amendment of 2026-12-23): the sensors of a LEGO robot, read through its gate's `robot.state` as reader streams. Against a stand-in for the gate
(tests/lego_gate.py), the conformance kit, and the Reader's own face. No brick: the driver has never read a real one."""

import os
import time
import unittest
from unittest import mock

from outpost_sensor import conformance, registry
from outpost_sensor.conformance import DriverConformance
from outpost_sensor.device import DeviceError, ReadingSample
from outpost_sensor.drivers.lego import LegoDevice, LegoDriver
from outpost_sensor.reader import Reader

from helpers import FoxgloveClient, decode_reading
from lego_gate import NXT, StubRobotGate


class GateCase(unittest.TestCase):
    def gate(self, **kw) -> StubRobotGate:
        g = StubRobotGate(**kw)
        self.addCleanup(g.close)
        return g

    def device(self, gate, **kw) -> LegoDevice:
        d = LegoDevice(gate.address, **kw)
        self.addCleanup(d.close)
        return d

    def samples(self, d: LegoDevice, names, n=1, timeout=3.0) -> dict:
        d.start(names)
        out, end = {}, time.monotonic() + timeout
        while any(len(out.get(x, [])) < n for x in names):
            self.assertLess(time.monotonic(), end, f"{ {k: len(v) for k, v in out.items()} } of {n} each")
            s = d.read(0.2)
            if s is not None:
                out.setdefault(s.stream, []).append(s)
        return out


class TestDriver(GateCase):
    def test_it_is_registered_as_lego_and_found_by_the_address_it_is_given(self):
        self.assertIn("lego", registry.discover())
        driver = LegoDriver()
        self.assertEqual((driver.kinds, driver.detect()), (("range", "colour", "touch"), []))
        g = self.gate()
        self.assertEqual(driver.device_at(g.address).serial, g.address)
        for bad in ("nonsense", "host:0", "host:99999", ""):
            with self.assertRaises(ValueError):
                driver.device_at(bad)


class TestStreams(GateCase):
    def test_a_stream_for_each_sensor_the_gate_reports_named_for_its_kind_and_port(self):
        d = self.device(self.gate())
        d.open()
        modes = {m.name: m for m in d.streams()}
        self.assertEqual(sorted(modes), ["colour2", "proximity3", "range4", "touch1"])
        self.assertEqual({n: m.kind for n, m in modes.items()}, {"colour2": "colour", "proximity3": "range", "range4": "range", "touch1": "touch"})
        self.assertTrue(all((m.width, m.height, m.encoding) == (0, 0, "outpost.Reading") and m.fps == 20 for m in modes.values()))

    def test_the_nxt_gates_words_give_the_same_streams_with_the_colour_as_a_colour_id(self):
        d = self.device(self.gate(sensors=NXT))
        d.open()
        self.assertEqual(sorted(m.name for m in d.streams()), ["colour3", "range4", "touch1"])

    def test_a_sensor_the_driver_has_no_stream_for_is_left_out_and_said(self):
        d = self.device(self.gate(sensors={"2": {"kind": "sound", "value": 4}, "4": {"kind": "ultrasonic", "value": 10}}))
        d.open()
        self.assertEqual([m.name for m in d.streams()], ["range4"])
        self.assertEqual(d.telemetry()["left_out"], {"2": "sound"})

    def test_a_gate_with_none_of_them_is_refused_at_open(self):
        d = self.device(self.gate(sensors={}))
        with self.assertRaisesRegex(DeviceError, "no sensor"):
            d.open()


class TestValues(GateCase):
    def test_an_ultrasonic_reading_is_a_distance_in_centimetres_and_nothing_in_range_is_not_valid(self):
        g = self.gate()
        d = self.device(g)
        d.open()
        first = self.samples(d, ["range4"])["range4"][0]
        self.assertEqual((first.kind, first.mode, first.valid, first.values), ("range", "US-DIST-CM", True, (("distance", 123.4, "cm", None),)))
        g.set("4", value=None)
        time.sleep(0.15)
        d.stop()
        again = self.samples(d, ["range4"], n=3)["range4"]
        self.assertEqual((again[-1].valid, again[-1].values), (False, ()))

    def test_the_nxt_ultrasonics_255_is_nothing_in_range(self):
        d = self.device(self.gate(sensors=NXT))
        d.open()
        s = self.samples(d, ["range4"])["range4"][0]
        self.assertEqual((s.valid, s.values), (False, ()))

    def test_the_ev3_colour_sensor_in_reflect_mode_is_a_reflected_level(self):
        d = self.device(self.gate())
        d.open()
        s = self.samples(d, ["colour2"])["colour2"][0]
        self.assertEqual((s.kind, s.mode, s.values), ("colour", "COL-REFLECT", (("reflected", 57.0, "%", None),)))

    def test_the_nxt_colour_sensor_gives_a_colour_id_and_the_gates_name_for_it(self):
        d = self.device(self.gate(sensors=NXT))
        d.open()
        s = self.samples(d, ["colour3"])["colour3"][0]
        self.assertEqual(s.values, (("colour_id", 5.0, None, "red"),))

    def test_the_infrared_sensor_is_a_level_from_0_to_100_and_not_a_distance(self):
        d = self.device(self.gate())
        d.open()
        s = self.samples(d, ["proximity3"])["proximity3"][0]
        self.assertEqual((s.kind, s.mode, s.values), ("range", "IR-PROX", (("proximity", 64.0, "level", None),)))

    def test_a_sensor_the_gate_did_not_put_in_a_mode_this_driver_reads_is_not_valid_and_says_its_mode(self):
        g = self.gate()
        g.set("3", mode="IR-SEEK", value=-20.0)
        g.set("2", mode="COL-RAW-REFLECT", value=300.0)
        d = self.device(g)
        d.open()
        got = self.samples(d, ["proximity3", "colour2"])
        self.assertEqual((got["proximity3"][0].mode, got["proximity3"][0].valid, got["proximity3"][0].values), ("IR-SEEK", False, ()))
        self.assertEqual((got["colour2"][0].mode, got["colour2"][0].valid, got["colour2"][0].values), ("COL-RAW-REFLECT", False, ()))

    def test_a_touch_sensor_is_pressed_or_not_and_counts_the_edges_it_saw(self):
        g = self.gate()
        d = self.device(g)
        d.open()
        d.start(["touch1"])
        seen = []
        for press in (0, 1, 1, 0):
            g.set("1", value=press)
            end = time.monotonic() + 0.3
            while time.monotonic() < end:
                s = d.read(0.1)
                if s is not None:
                    seen.append(dict((n, v) for n, v, *_ in s.values))
        self.assertEqual(seen[0], {"pressed": 0.0, "edges": 0.0})
        self.assertEqual(seen[-1], {"pressed": 0.0, "edges": 2.0})
        self.assertIn({"pressed": 1.0, "edges": 1.0}, seen)

    def test_the_sequence_counts_each_stream_and_the_time_does_not_go_back(self):
        d = self.device(self.gate())
        d.open()
        got = self.samples(d, ["range4", "touch1"], n=4)
        for stream, rows in got.items():
            self.assertEqual([r.sequence for r in rows][:4], sorted({r.sequence for r in rows})[:4], stream)
            self.assertEqual([r.device_ns for r in rows], sorted(r.device_ns for r in rows))
        self.assertTrue(all(isinstance(r, ReadingSample) for rows in got.values() for r in rows))

    def test_it_delivers_at_about_the_poll_rate_and_no_faster(self):
        d = self.device(self.gate(), poll_hz=20.0)
        d.open()
        d.start(["range4"])
        start, n = time.monotonic(), 0
        while time.monotonic() - start < 1.0:
            if d.read(0.2) is not None:
                n += 1
        self.assertTrue(12 <= n <= 22, n)


class TestTruthAndGate(GateCase):
    def test_it_asks_the_gate_for_hello_and_robot_state_and_nothing_else(self):
        g = self.gate()
        d = self.device(g)
        d.open()
        self.samples(d, ["range4"], n=3)
        d.close()
        self.assertEqual(set(g.asked), {"hello", "robot.state"})       # gate.who is the reader's lease check, not the driver's
        self.assertFalse([m for m in g.asked if m.startswith(("robot.move", "gate.acquire", "sim.", "fake."))])

    def test_a_gate_that_is_not_there_is_a_device_error_naming_it(self):
        g = self.gate()
        address = g.address
        g.close()
        with self.assertRaisesRegex(DeviceError, "gate"):
            LegoDevice(address).open()

    def test_a_gate_that_speaks_a_newer_protocol_is_refused(self):
        with self.assertRaisesRegex(DeviceError, "protocol"):
            self.device(self.gate(protocol=99)).open()

    def test_the_identity_names_the_gate_and_says_the_sensors_have_no_serial_of_their_own(self):
        g = self.gate(name="ev3-gate")
        d = self.device(g)
        d.open()
        ident, link = d.identity(), d.link()
        self.assertEqual((ident.maker, ident.serial), ("LEGO", g.address))
        self.assertEqual((link.kind, link.address), ("gate", g.address))
        self.assertEqual(d.calibration()[0], {})
        self.assertEqual({p: s["kind"] for p, s in d.telemetry()["ports"].items()}, {"1": "touch", "2": "colour", "3": "infrared", "4": "ultrasonic"})
        self.assertEqual(d.telemetry()["gate"], "ev3-gate")


TOKEN = "t0ken-of-the-host-service"


class TestToken(GateCase):
    """A gate bound beyond loopback (outpost_gate core.py) refuses `robot.state` until a `hello` carries its token; the driver sends the one libs/legoconnect sends: $OUTPOST_HOST_TOKEN."""

    def test_a_gate_that_needs_a_token_is_read_with_the_hosts_token_from_the_environment(self):
        g = self.gate(token=TOKEN)
        with mock.patch.dict(os.environ, {"OUTPOST_HOST_TOKEN": TOKEN}):
            d = self.device(g)
            d.open()
        got = self.samples(d, ["range4"], n=2)
        self.assertTrue(got["range4"][0].valid)

    def test_without_the_token_the_open_says_the_gate_refused_it_as_unauthorized(self):
        g = self.gate(token=TOKEN)
        with mock.patch.dict(os.environ, {}, clear=False):
            os.environ.pop("OUTPOST_HOST_TOKEN", None)
            with self.assertRaisesRegex(DeviceError, "unauthorized"):
                self.device(g).open()

    def test_a_wrong_token_is_refused_and_never_echoed(self):
        g = self.gate(token=TOKEN)
        with mock.patch.dict(os.environ, {"OUTPOST_HOST_TOKEN": "not-the-token"}):
            with self.assertRaises(DeviceError) as ctx:
                self.device(g).open()
        self.assertNotIn("not-the-token", str(ctx.exception))

    def test_a_gate_on_loopback_without_a_token_is_read_as_before_and_the_token_is_not_sent_when_unset(self):
        g = self.gate()
        sent = []
        with mock.patch.dict(os.environ, {}, clear=False):
            os.environ.pop("OUTPOST_HOST_TOKEN", None)
            d = self.device(g)
            real = d._call
            d._call = lambda m, p=None: (sent.append((m, p)), real(m, p))[1]
            d.open()
        self.assertEqual(sent[0], ("hello", {"client": "outpost-sensor"}))


class TestTimeBound(GateCase):
    def test_a_gate_that_answers_a_byte_at_a_time_is_given_up_on_within_the_total_bound_not_per_read(self):
        g = self.gate(dribble_s=0.02)       # a reply of about 100 bytes takes 2 s; each byte is well inside a per-read timeout
        d = self.device(g, timeout=0.5)
        start = time.monotonic()
        with self.assertRaisesRegex(DeviceError, "did not answer"):
            d.open()
        self.assertLess(time.monotonic() - start, 1.5)


class TestConforms(DriverConformance):
    driver = LegoDriver()

    def make_device(self):
        g = StubRobotGate()
        self.addCleanup(g.close)
        return LegoDevice(g.address)


class TestThroughTheReader(GateCase):
    def test_its_streams_run_from_the_start_because_reading_a_gate_needs_no_controller(self):
        reader = Reader(LegoDevice(self.gate().address), "ev3", 0)
        self.addCleanup(reader.close)
        self.assertEqual(sorted(reader.active()), ["colour2", "proximity3", "range4", "touch1"])

    def test_a_reader_publishes_each_stream_as_outpost_reading_and_says_its_rate_as_delivered(self):
        g = self.gate()
        reader = Reader(LegoDevice(g.address), "ev3", 0)
        self.addCleanup(reader.close)
        reader.start_streams(["range4", "touch1"])
        client = FoxgloveClient(reader.ws_port)
        self.addCleanup(client.close)
        client.subscribe("/ev3/range4")
        item = client.next(5.0)
        while item[0] != "data":
            item = client.next(5.0)
        got = decode_reading(item[3])
        self.assertEqual((item[1], got["kind"], got["mode"], got["valid"], got["values"][0]["name"], got["values"][0]["value"]), ("/ev3/range4", "range", "US-DIST-CM", True, "distance", 123.4))
        time.sleep(1.2)
        rate = reader.stats_message()["streams"]["range4"]["rate_hz"]
        self.assertTrue(10 < rate < 25, rate)


if __name__ == "__main__":
    unittest.main()
