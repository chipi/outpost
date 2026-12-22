"""The reader writes a Workshop recording as a run (RFC-0042's amendment of 2026-12-22, A2): `record.start` with a `run` header against the fake device,
the run read back by `runfile`'s own Catalog (live while recording, ended after the stop), the heartbeat on an idle reader with a clock that is injected,
the time clamp, the plain mode unchanged, and the refusals of a bad header. Every run goes to a temporary data folder."""

import hashlib
import json
import os
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

from foxglove_schemas_protobuf.RawImage_pb2 import RawImage
from google.protobuf import descriptor_pb2, descriptor_pool, message_factory
from google.protobuf.json_format import MessageToDict
from mcap.reader import make_reader
from runfile import catalog, keys, mcapio, schemas, sensors
from runfile.catalog import Catalog

from outpost_sensor import cli
from outpost_sensor.drivers.fake import FakeDevice
from outpost_sensor.reader import Reader
from outpost_sensor.control import ControlServer
from helpers import Rpc

KEY = "stand/unmapped/cam-20261222t101500z"


def header(key=KEY, **over) -> dict:
    h = {"key": key, "robot": {"name": "stand"}, "scene": "unmapped", "kind": "bench",
         "session": {"role": "explore", "bench": None, "note": "a wall at 1 m", "units": [{"label": "Cam", "sensor": "fake"}], "preset": None}}
    h.update(over)
    return h


class Offset:
    """A monotonic clock the test moves: the real one plus a jump, so a run's idle time passes without sleeping."""

    def __init__(self):
        self.jump = 0.0

    def __call__(self) -> float:
        return time.monotonic() + self.jump


class RunCase(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="run-writer-", dir=os.environ.get("TMPDIR")))
        self.addCleanup(lambda: __import__("shutil").rmtree(self.tmp, ignore_errors=True))
        self.data = self.tmp / "data"
        self.runs = self.data / "runs"
        self.rec_folder = self.tmp / "rec"
        self.rec_folder.mkdir()
        self.clock = Offset()
        self.clients = []

    def build(self, **args):
        args.setdefault("recordings", self.rec_folder)
        args.setdefault("runs", self.runs)
        args.setdefault("clock", self.clock)
        self.reader = Reader(FakeDevice(), "cam", 0, **args)
        self.server = ControlServer(self.reader, 0)
        self.addCleanup(self.cleanup)
        c = Rpc(self.server.port)
        self.clients.append(c)
        c.call("controller.acquire")
        c.call("streams.start", names=["depth", "color"])
        return c

    def cleanup(self):
        for c in self.clients:
            c.close()
        self.server.close()
        self.reader.close()

    def catalog(self) -> Catalog:
        cat = Catalog(self.data, self.tmp / "index.sqlite")
        self.addCleanup(cat.index.db.close)
        return cat

    def run_dir(self, key=KEY) -> Path:
        return self.runs.joinpath(*keys.split_key(key))

    def wait(self, predicate, what, timeout=8.0):
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            if predicate():
                return
            time.sleep(0.05)
        self.fail(f"never became true: {what}")

    def settled(self, c: Rpc):
        """The stop was answered, and the compaction that follows it is over."""
        self.wait(lambda: not c.call("record.status")["result"]["compacting"], "the compaction finished")


class TestRunMode(RunCase):
    def test_a_run_is_written_listed_live_and_ended_with_its_session_parts_and_channels(self):
        c = self.build()
        started = c.call("record.start", streams=["depth", "color"], run=header())["result"]
        self.assertTrue(started["recording"])
        self.assertEqual((started["run"], started["runs_folder"]), (KEY, str(self.runs)))
        time.sleep(1.6)

        cat = self.catalog()
        cat.scan()
        (listed,) = cat.list_runs()
        self.assertEqual((listed["key"], listed["status"], listed["robot"], listed["scene"], listed["kind"]), (KEY, "live", "stand", "unmapped", "bench"))
        self.assertEqual((listed["unit"], listed["role"]), ("Cam", "explore"))  # the Observatory's columns read the session the reader wrote

        stopped = c.call("record.stop")["result"]
        self.assertFalse(stopped["recording"])
        self.assertEqual((stopped["last"]["reason"], stopped["last"]["run"], stopped["last"]["reordered"]), ("stopped", KEY, 0))
        self.settled(c)
        self.assertEqual(c.call("record.status")["result"]["last"]["compaction"], None)

        d = self.run_dir()
        self.assertTrue((d / mcapio.FINAL).exists() and not (d / mcapio.LIVE).exists() and not (d / mcapio.LOCK).exists())
        cat = self.catalog()
        cat.scan()
        (listed,) = cat.list_runs()
        ident = c.call("device.identity")["result"]
        self.assertEqual((listed["status"], listed["unit"], listed["serial"], listed["role"]), ("ended", "Cam", ident["serial"], "explore"))

        by_kind = {}
        for _t, kind, p in mcapio.read(d):
            by_kind.setdefault(kind, []).append(p)
        run = by_kind["run"][0]
        self.assertEqual((run["key"], run["robot"], run["scene"], run["kind"], run["writer"]["program"]), (KEY, {"name": "stand"}, "unmapped", "bench", "outpost-sensor"))
        s = run["session"]
        self.assertEqual({k: s[k] for k in ("role", "bench", "note", "units", "preset")}, header()["session"])
        self.assertEqual(s["device"], ident)
        self.assertEqual(s["link"]["port_path"], "fake-1-2")
        self.assertEqual(s["calibration_sha256"], c.call("calibration.read")["result"]["sha256"])
        self.assertEqual(s["capabilities"], c.call("device.capabilities")["result"])
        self.assertEqual(s["settings"], {"fake.preset": "default", "fake.noise_mm": 2.0, "detections.threshold": 0.25})
        self.assertEqual(set(s["modes"]), {"depth", "color"})
        self.assertEqual((s["recording"]["decimate_hz"], s["recording"]["max_s"], s["recording"]["streams"]), (5.0, 300.0, ["depth", "color"]))
        self.assertEqual((s["reader"]["contract"], s["reader"]["host_os"] != ""), (1, True))
        dump = s["settings_dump"]  # the fake device makes the maker's dump a real one has
        self.assertEqual(set(dump), {"sha256", "format", "name"})
        self.assertEqual(hashlib.sha256((d / "settings-dump" / dump["name"]).read_bytes()).hexdigest(), dump["sha256"])
        (part,) = run["parts"]
        self.assertEqual(part["settings_sha256"], dump["sha256"])
        self.assertEqual((part["program"], part["sensor"], part["streams"], part["rate_hz"], part["calibration_sha256"], part["device"]["serial"]),
                         ("outpost-sensor", "cam", ["depth", "color"], 5.0, s["calibration_sha256"], ident["serial"]))
        self.assertEqual(by_kind["end"][0]["verdict"], "ended")
        self.assertEqual((by_kind["end"][0]["reason"], by_kind["end"][0]["reordered"], by_kind["end"][0]["dropped_frames"]), ("stopped", 0, 0))
        self.assertGreater(by_kind["end"][0]["frames"]["depth"], 3)

        topics = {}
        with open(d / mcapio.FINAL, "rb") as f:
            for _, ch, msg in make_reader(f).iter_messages():
                topics.setdefault(ch.topic, []).append(msg)
        self.assertTrue({"/cam/depth", "/cam/color", "/cam/stats", "/cam/calibration", "/miniview/run", "/miniview/end"} <= set(topics), sorted(topics))
        self.assertTrue(all(sensors.channel(t) is not None for t in topics if not t.startswith("/miniview")))
        mode = c.call("streams.list")["result"]
        img = RawImage.FromString(topics["/cam/depth"][0].data)  # the SDK's encode() is a RawImage the run's descriptor parses
        depth = next(m for m in s["modes"].values() if m["name"] == "depth")
        self.assertEqual((img.width, img.height, img.encoding), (depth["width"], depth["height"], depth["encoding"]), mode)

    def test_the_workshops_provenance_is_the_runs(self):
        """RFC-0043 section 3.4 (integration step e): the Workshop knows the unit and its page and gives their provenance in the header; the reader writes it as given."""
        prov = {"sensors": [{"id": "fake", "revision": 2, "blob": "a" * 40}], "units": [{"label": "Cam", "sensor": "fake", "serial": "S1", "hardware_revision": None, "firmware": "1", "sha256": "b" * 64}]}
        c = self.build()
        self.assertTrue(c.call("record.start", streams=["depth", "color"], run=header(provenance=prov))["result"]["recording"])
        c.call("record.stop")
        self.settled(c)
        run = next(p for _t, kind, p in mcapio.read(self.run_dir()) if kind == "run")
        self.assertEqual(run["provenance"], prov)

    def test_a_header_with_no_provenance_gives_a_run_with_none(self):
        c = self.build()
        c.call("record.start", streams=["depth", "color"], run=header())
        c.call("record.stop")
        self.settled(c)
        run = next(p for _t, kind, p in mcapio.read(self.run_dir()) if kind == "run")
        self.assertNotIn("provenance", run)

    def test_the_sdk_writes_the_messages_and_fields_the_run_format_names(self):
        """RFC-0042's "not verified": the SDK's descriptor bytes are not the run format's (it is a different build of the same .proto), so the test compares
        what a reader of the message needs, every message type's fields by name, number and type, and parses the SDK's bytes with the run format's schema."""
        c = self.build()
        c.call("record.start", streams=["depth", "color"])  # the plain file: the SDK's own `channel.log`
        time.sleep(0.7)
        c.call("record.stop")
        (path,) = self.rec_folder.glob("*.mcap")
        with open(path, "rb") as f:
            reader = make_reader(f)
            by_name = {sch.name: sch for sch in reader.get_summary().schemas.values()}
            first = {}
            for sch, ch, msg in reader.iter_messages():
                first.setdefault(sch.name, msg.data)

        def fields(blob):
            fds = descriptor_pb2.FileDescriptorSet.FromString(blob)
            return {f"{fd.package}.{m.name}": sorted((x.name, x.number, x.type, x.label, x.type_name) for x in m.field) for fd in fds.file for m in fd.message_type}

        for name in ("foxglove.RawImage", "foxglove.CompressedImage", "foxglove.CameraCalibration", "outpost.SensorStats"):
            ours, theirs = fields(by_name[name].data), fields(schemas.schema_for(name)[1])
            self.assertEqual({k: theirs[k] for k in ours if k in theirs}, {k: ours[k] for k in ours if k in theirs}, f"{name}: the messages' fields")
            self.assertIn(name, theirs)
            pool = descriptor_pool.DescriptorPool()
            for fd in descriptor_pb2.FileDescriptorSet.FromString(schemas.schema_for(name)[1]).file:
                pool.Add(fd)
            cls = message_factory.GetMessageClass(pool.FindMessageTypeByName(name))
            self.assertTrue(cls.FromString(first[name]).IsInitialized(), name)  # the SDK's bytes parse with the run format's schema
            self.assertEqual(MessageToDict(cls.FromString(first[name])), MessageToDict(self._sdk_class(by_name[name], name).FromString(first[name])), name)

    @staticmethod
    def _sdk_class(schema, name):
        pool = descriptor_pool.DescriptorPool()
        for fd in descriptor_pb2.FileDescriptorSet.FromString(schema.data).file:
            pool.Add(fd)
        return message_factory.GetMessageClass(pool.FindMessageTypeByName(name))

    def test_the_reader_idle_past_the_stopped_window_stays_live_by_its_heartbeats(self):
        c = self.build()
        rec = self.reader.recorder
        c.call("record.start", streams=["depth", "color"], run=header())
        time.sleep(0.8)
        with mock.patch.object(rec, "on_frame"), mock.patch.object(rec, "on_tick"), mock.patch.object(rec, "on_phone_status"):  # the device goes quiet
            time.sleep(0.6)  # what was queued is written
            d = self.run_dir()
            live = d / mcapio.LIVE
            info = json.loads((d / mcapio.LOCK).read_text())
            (d / mcapio.LOCK).write_text(json.dumps({**info, "pid_ns": info["pid_ns"] + 1}))  # another container's writer: its PID is not believed, only growth counts
            self.assertTrue(mcapio.lock_is_foreign(d) and not mcapio.writer_alive(d))
            beats = lambda: sum(1 for _t, k, _p in mcapio.Follower(d).poll() if k == "alive")
            cat = self.catalog()
            before = beats()
            for round_ in range(3):
                old = time.time() - 2 * catalog.STOPPED_AFTER_S
                os.utime(live, (old, old))  # as if nothing had been written for twice the window
                self.clock.jump += mcapio.HEARTBEAT_S + 1  # and the reader's clock passes the heartbeat without a second of sleep
                self.wait(lambda: live.stat().st_mtime > old + catalog.STOPPED_AFTER_S, f"round {round_}: a heartbeat grew the file")
                ld = catalog.Loaded(KEY, d)
                ld.poll()
                self.assertEqual(cat.status(ld), "live", f"round {round_}")
            self.assertGreaterEqual(beats() - before, 3)
        c.call("record.stop")
        self.settled(c)

    def test_time_going_backwards_is_clamped_and_counted(self):
        c = self.build()
        rec = self.reader.recorder
        c.call("record.start", streams=["depth"], run=header())
        time.sleep(0.5)
        with mock.patch.object(rec, "on_frame"), mock.patch.object(rec, "on_tick"), mock.patch.object(rec, "on_phone_status"):
            time.sleep(0.5)
            s = rec._session
            frame = self.reader.latest_frame("depth")
            base = s.sink.base_ns
            s.q.put((frame, base + 60 * 10**9))  # arrived at 60 s ...
            s.q.put((frame, base + 40 * 10**9))  # ... and one that arrived at 40 s was queued after it
            s.q.put((frame, base + 70 * 10**9))
            self.wait(lambda: s.q.empty(), "the queue drained")
            time.sleep(0.3)
        c.call("record.stop")
        self.settled(c)
        d = self.run_dir()
        end = next(p for _t, k, p in mcapio.read(d) if k == "end")
        self.assertEqual(end["reordered"], 1)
        with open(d / mcapio.FINAL, "rb") as f:
            times = [m.log_time for _, ch, m in make_reader(f).iter_messages() if ch.topic == "/cam/depth"]
        self.assertEqual(times, sorted(times))
        late = [t for t in times if t >= base + 60 * 10**9]
        self.assertEqual(late[:2], [base + 60 * 10**9] * 2, "the 40 s message took the time of the 60 s one")

    def test_the_settings_dump_goes_beside_the_run_with_its_sha_in_the_session(self):
        c = self.build()
        dump = mock.Mock(sha256="ab" * 32, format="json", media_type="application/json", data=b'{"pipeline": 1}')
        dump.name = "../pipeline.json"  # a maker's name never climbs out of the run's folder
        with mock.patch.object(self.reader, "current_dump", return_value=dump):
            c.call("record.start", streams=["depth"], run=header())
        time.sleep(0.5)
        c.call("record.stop")
        self.settled(c)
        d = self.run_dir()
        self.assertEqual((d / "settings-dump" / "pipeline.json").read_bytes(), b'{"pipeline": 1}')
        run = next(p for _t, k, p in mcapio.read(d) if k == "run")
        self.assertEqual(run["session"]["settings_dump"], {"sha256": "ab" * 32, "format": "json", "name": "../pipeline.json"})
        self.assertEqual(run["parts"][0]["settings_sha256"], "ab" * 32)
        cat = self.catalog()
        cat.scan()
        self.assertEqual([r["key"] for r in cat.list_runs()], [KEY])  # the folder is no run, and the scan does not trip on it

    def test_the_cap_ends_the_run_with_its_reason(self):
        c = self.build()
        c.call("record.start", streams=["depth"], max_s=0.5, run=header())
        self.wait(lambda: not c.call("record.status")["result"]["recording"], "the cap")
        self.settled(c)
        last = c.call("record.status")["result"]["last"]
        self.assertEqual(last["reason"], "cap")
        end = next(p for _t, k, p in mcapio.read(self.run_dir()) if k == "end")
        self.assertEqual((end["verdict"], end["reason"]), ("ended", "cap"))

    def test_a_disk_without_room_to_compact_leaves_a_closed_live_file_and_says_so(self):
        c = self.build()
        c.call("record.start", streams=["depth"], run=header())
        time.sleep(0.6)
        free_after = {"n": 0}

        def usage(folder):  # room to record (the minimum) until the stop, then less than the live file
            return mock.Mock(free=10**12 if not free_after["n"] else 10)

        self.reader.recorder._disk_usage = usage
        self.reader.recorder.min_free = 0
        free_after["n"] = 1
        c.call("record.stop")
        self.settled(c)
        d = self.run_dir()
        self.assertEqual(sorted(p.name for p in d.iterdir()), [mcapio.LIVE, "settings-dump"])
        end = next(p for _t, k, p in mcapio.read(d) if k == "end")
        self.assertIn("not compacted", end["compaction"])
        self.assertIn("not compacted", c.call("record.status")["result"]["last"]["compaction"])
        cat = self.catalog()
        cat.scan()
        (listed,) = cat.list_runs()
        self.assertEqual(listed["status"], "ended")  # the catalog reads it as ended by its end record
        mcapio.compact(d)  # and compact finishes it later, wherever the file is
        self.assertTrue((d / mcapio.FINAL).exists())


SNAP = "stand/unmapped/cam-20261222t101500z-snap"


def snap_header(**over) -> dict:
    h = header(SNAP)
    h["session"] = {**h["session"], "role": "snapshot", "note": ""}
    h.update(over)
    return h


class TestSnapshotRun(RunCase):
    def test_a_snapshot_with_a_run_header_is_a_finished_run_of_role_snapshot(self):
        c = self.build()
        time.sleep(0.5)
        reply = c.call("snapshot", streams=["depth", "color"], run=snap_header())["result"]
        self.assertEqual((reply["run"], reply["compaction"], reply["folder"]), (SNAP, None, str(self.runs)))
        d = self.run_dir(SNAP)
        self.assertEqual(sorted(p.name for p in d.iterdir()), sorted([mcapio.FINAL, "settings-dump"]))
        kinds = [(k, p) for _t, k, p in mcapio.read(d)]
        self.assertEqual([k for k, _ in kinds if k != "sensor"], ["run", "end"])
        run, end = kinds[0][1], kinds[-1][1]
        self.assertEqual((run["session"]["role"], run["kind"], run["robot"]), ("snapshot", "bench", {"name": "stand"}))
        self.assertEqual((end["verdict"], end["reason"], end["frames"]), ("ended", "snapshot", {"depth": 1, "color": 1}))
        topics = sorted(p["topic"] for k, p in kinds if k == "sensor")
        self.assertEqual(topics, ["/cam/calibration", "/cam/calibration", "/cam/color", "/cam/depth", "/cam/stats"])
        with open(d / mcapio.FINAL, "rb") as f:
            times = {m.log_time for _, ch, m in make_reader(f).iter_messages() if ch.topic.startswith("/cam/")}
        self.assertEqual(len(times), 1, "one record time")
        cat = self.catalog()
        cat.scan()
        (listed,) = cat.list_runs()
        self.assertEqual((listed["status"], listed["role"], listed["unit"]), ("ended", "snapshot", "Cam"))
        self.assertEqual(cat.list_runs(role="explore"), [])  # the unit's list of recordings has none of it

    def test_a_snapshot_header_must_say_snapshot_and_a_snapshot_is_not_overwritten(self):
        c = self.build()
        time.sleep(0.5)
        bad = c.call("snapshot", streams=["depth"], run=header(SNAP))  # role explore
        self.assertEqual(bad["error"]["code"], -32602)
        self.assertIn("role", bad["error"]["message"])
        self.assertFalse(self.runs.exists() and any(self.runs.rglob("*")))
        c.call("snapshot", streams=["depth"], run=snap_header())
        again = c.call("snapshot", streams=["depth"], run=snap_header())
        self.assertEqual(again["error"]["data"]["code"], "run_exists")

    def test_a_snapshot_without_run_is_the_plain_file_still(self):
        c = self.build()
        time.sleep(0.5)
        reply = c.call("snapshot", streams=["depth"])["result"]
        self.assertNotIn("run", reply)
        self.assertTrue((self.rec_folder / reply["name"]).is_file())
        self.assertFalse(self.runs.exists())


class TestPlainMode(RunCase):
    def test_a_start_without_run_writes_the_plain_file_and_no_run(self):
        c = self.build()
        started = c.call("record.start", streams=["depth", "color"], note="plain")["result"]
        self.assertNotIn("run", started)
        time.sleep(0.8)
        stopped = c.call("record.stop")["result"]
        self.assertEqual((stopped["last"]["reason"], "run" in stopped["last"], stopped["compacting"]), ("stopped", False, False))
        (path,) = self.rec_folder.glob("cam-*.mcap")
        with open(path, "rb") as f:
            meta = {m.name: m.metadata for m in make_reader(f).iter_metadata()}
        self.assertEqual((meta["outpost.recording"]["kind"], meta["outpost.recording"]["note"], meta["outpost.recording.end"]["reason"]), ("record", "plain", "stopped"))
        self.assertFalse(self.runs.exists(), "a plain recording makes no runs folder")

    def test_a_reader_with_no_runs_folder_records_plain_files_and_refuses_a_run_with_why(self):
        c = self.build(runs=None, runs_why="no runs folder: nothing here")
        reply = c.call("record.start", streams=["depth"], run=header())
        self.assertEqual((reply["error"]["code"], reply["error"]["data"]["code"]), (-32000, "no_runs_folder"))
        self.assertIn("nothing here", reply["error"]["message"])
        self.assertTrue(c.call("record.start", streams=["depth"])["result"]["recording"])
        c.call("record.stop")


class TestBadHeader(RunCase):
    def refused(self, c, h, params=None, code=-32602, text=""):
        reply = c.call("record.start", streams=["depth"], run=h, **(params or {}))
        self.assertEqual(reply["error"]["code"], code, reply)
        self.assertIn(text, reply["error"]["message"])
        self.assertFalse(c.call("record.status")["result"]["recording"])
        self.assertFalse(self.runs.exists() and any(self.runs.rglob("*")), "a refusal leaves nothing on disk")
        return reply

    def test_a_header_that_is_not_a_desk_recording_is_refused_with_why(self):
        c = self.build()
        self.refused(c, header(robot={"name": "oak-1"}), text="robot")
        self.refused(c, header(robot={"name": "stand", "radius": 1}), text="robot")
        self.refused(c, header(key="oak-1/unmapped/x"), text="stand")
        self.refused(c, header(kind="explore"), text="bench")
        self.refused(c, header(kind="goal"), text="bench")  # a session belongs to kind bench only
        self.refused(c, header(key="stand/unmapped"), text="run.key")
        self.refused(c, header(key="stand/unmapped/Has Caps"), text="run.key")
        self.refused(c, header(scene=""), text="scene")
        self.refused(c, "a string", text="object")
        self.refused(c, {**header(), "uuid": "x"}, text="uuid")
        self.refused(c, {**header(), "parts": []}, text="parts")
        no_kind = header()
        del no_kind["kind"]
        self.refused(c, no_kind, text="'kind' is missing")

    def test_a_provenance_that_is_not_the_run_formats_is_refused(self):
        c = self.build()
        self.refused(c, header(provenance="x"), text="run.provenance")
        self.refused(c, header(provenance={"sensors": [{"id": "fake"}]}), text="run.provenance")
        self.refused(c, header(provenance={"extra": 1}), text="run.provenance")

    def test_a_session_that_is_not_the_workshops_part_is_refused(self):
        c = self.build()
        base = header()["session"]
        self.refused(c, header(session={**base, "device": {"serial": "x"}}), text="device")  # a reader's key collides with the Workshop's
        self.refused(c, header(session={**base, "color": "red"}), text="no such key")
        self.refused(c, header(session={**base, "role": "snapshot"}), text="role")
        self.refused(c, header(session={**base, "units": [{"label": 1}]}), text="units")
        self.refused(c, header(session={**base, "note": "x" * 501}), text="note")
        self.refused(c, header(session={**base, "preset": {"name": "p"}}), text="preset")
        self.refused(c, header(session="x"), text="session")

    def test_a_note_beside_a_run_is_refused_and_an_existing_run_is_a_refusal_not_an_overwrite(self):
        c = self.build()
        self.refused(c, header(), {"note": "twice"}, text="note")
        c.call("record.start", streams=["depth"], run=header())
        time.sleep(0.4)
        c.call("record.stop")
        self.settled(c)
        reply = c.call("record.start", streams=["depth"], run=header())
        self.assertEqual((reply["error"]["code"], reply["error"]["data"]["code"]), (-32000, "run_exists"))
        self.assertTrue((self.run_dir() / mcapio.FINAL).exists())

    def test_a_run_of_a_full_disk_is_refused(self):
        c = self.build(min_free_bytes=10**15)
        reply = c.call("record.start", streams=["depth"], run=header())
        self.assertEqual(reply["error"]["data"]["code"], "low_disk")
        self.assertFalse(self.run_dir().exists())


class TestRunsFolder(unittest.TestCase):
    def test_the_runs_folder_comes_from_the_installation_the_flag_names_or_the_machines_own(self):
        tmp = Path(tempfile.mkdtemp(prefix="run-writer-", dir=os.environ.get("TMPDIR")))
        self.addCleanup(lambda: __import__("shutil").rmtree(tmp, ignore_errors=True))
        inst = tmp / "installation.json"
        inst.write_text(json.dumps({"installation": 1, "data": str(tmp / "data")}))
        self.assertEqual(cli.runs_folder(inst), (tmp / "data" / "runs", ""))
        with mock.patch.dict(os.environ, {"OUTPOST_INSTALLATION": str(inst)}):
            self.assertEqual(cli.runs_folder(None), (tmp / "data" / "runs", ""))
        with mock.patch.dict(os.environ, {"OUTPOST_INSTALLATION": str(tmp / "none.json")}):
            runs, why = cli.runs_folder(None)  # the machine has none: a plain-file reader needs none
            self.assertTrue(runs is None and "no runs folder" in why, why)
        bad = tmp / "nodata.json"
        bad.write_text(json.dumps({"installation": 1}))
        with self.assertRaises(Exception):
            cli.runs_folder(bad)  # a file that was named and cannot be used is an error, not a silent default


if __name__ == "__main__":
    unittest.main()
