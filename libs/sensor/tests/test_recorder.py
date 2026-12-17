"""The reader's recorder (V5a): record and snapshot over the control seam against the fake device, the files read back with the
official `mcap` package, the cap, the free-space stop, the folder rules and the controller rule. Every recording goes to a temporary
folder or state folder: a test never writes to the user's own."""

import io
import json
import os
import tempfile
import threading
import time
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

from mcap.exceptions import McapError
from mcap.reader import make_reader
from mcap.records import Message, Metadata
from mcap.stream_reader import StreamReader

from outpost_sensor import recorder

from helpers import Rpc, free_reader


def read(path: Path):
    """(summary, metadata, {topic: [log_time, ...]}) of a finished recording, read with the official `mcap` package."""
    with open(path, "rb") as f:
        reader = make_reader(f)
        summary = reader.get_summary()
        meta = {m.name: m.metadata for m in reader.iter_metadata()}
        times = {}
        for _, channel, message in reader.iter_messages():
            times.setdefault(channel.topic, []).append(message.log_time)
    return summary, meta, times


class RecorderCase(unittest.TestCase):
    reader_args: dict = {}

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="recorder-", dir=os.environ.get("TMPDIR")))
        self.addCleanup(lambda: __import__("shutil").rmtree(self.tmp, ignore_errors=True))
        self.folder = self.tmp / "rec"
        self.folder.mkdir()
        self.clients = []
        self.build(**self.reader_args)

    def build(self, **args):
        args.setdefault("recordings", self.folder)
        self.reader, self.server = free_reader(args)
        self.addCleanup(self.cleanup)

    def cleanup(self):
        for c in self.clients:
            c.close()
        self.server.close()
        self.reader.close()

    def client(self) -> Rpc:
        c = Rpc(self.server.port)
        self.clients.append(c)
        return c

    def controller(self, streams=("depth", "color")) -> Rpc:
        c = self.client()
        c.call("controller.acquire")
        if streams:
            c.call("streams.start", names=list(streams))
        return c

    def wait_for(self, c: Rpc, predicate, timeout=6.0):
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            status = c.call("record.status")["result"]
            if predicate(status):
                return status
            time.sleep(0.05)
        self.fail(f"the status never became what was waited for: {status}")

    def files(self):
        return sorted(self.folder.glob("*.mcap"))


class TestRecord(RecorderCase):
    def test_a_recording_is_a_finished_mcap_file_with_the_channels_decimated_and_the_header(self):
        c = self.controller()
        started = c.call("record.start", streams=["depth", "color"], note="a wall at 1 m")["result"]
        self.assertTrue(started["recording"])
        self.assertEqual((started["decimate_hz"], started["cap_s"]), (5.0, 300.0))
        time.sleep(2.4)
        stopped = c.call("record.stop")["result"]
        self.assertFalse(stopped["recording"])
        self.assertEqual(stopped["last"]["reason"], "stopped")

        (path,) = self.files()
        self.assertRegex(path.name, r"^cam-\d{8}T\d{6}Z\.mcap$")
        summary, meta, times = read(path)
        self.assertEqual(set(times), {"/cam/depth", "/cam/color", "/cam/stats", "/cam/calibration"})
        for topic in ("/cam/depth", "/cam/color"):
            span = (times[topic][-1] - times[topic][0]) / 1e9
            rate = (len(times[topic]) - 1) / span
            self.assertAlmostEqual(rate, 5.0, delta=0.8, msg=f"{topic}: {len(times[topic])} frames over {span:.2f} s")
        self.assertEqual(stopped["last"]["frames"], {"depth": len(times["/cam/depth"]), "color": len(times["/cam/color"])})
        self.assertGreaterEqual(len(times["/cam/stats"]), 3)  # the stats channel every 0.5 s, recorded as it is published
        self.assertGreaterEqual(len(times["/cam/calibration"]), 3)

        head, end = meta["outpost.recording"], meta["outpost.recording.end"]
        ident = c.call("device.identity")["result"]
        link = c.call("device.link")["result"]
        cal = c.call("calibration.read")["result"]
        self.assertEqual(head["kind"], "record")
        self.assertEqual(head["host.os"], __import__("platform").platform())  # the session's SDK, firmware and host OS are all in the header
        self.assertEqual({k: head[f"unit.{k}"] for k in ("maker", "model", "serial", "firmware", "hardware_revision", "sdk")},
                         {k: ident[k] for k in ("maker", "model", "serial", "firmware", "hardware_revision", "sdk")})
        self.assertEqual((head["link.usb_speed"], head["link.port_path"], head["link.through_hub"]), ("3.2", "fake-1-2", "False"))
        self.assertEqual(head["calibration.sha256"], cal["sha256"])
        self.assertEqual(json.loads(head["calibration"]), cal["calibration"])
        self.assertEqual(json.loads(head["capabilities"]), c.call("device.capabilities")["result"])
        self.assertEqual(json.loads(head["settings"]), {"fake.preset": "default", "fake.noise_mm": 2.0, "detections.threshold": 0.25})
        self.assertEqual((head["note"], head["sensor"], head["decimate_hz"], head["max_s"]), ("a wall at 1 m", "cam", "5.0", "300.0"))
        self.assertEqual(json.loads(head["streams"]), ["depth", "color"])
        self.assertEqual((end["reason"], json.loads(end["frames"])), ("stopped", stopped["last"]["frames"]))

    def test_record_start_answers_with_the_file_on_disk_and_its_metadata_readable_by_the_path_it_names(self):
        c = self.controller()
        started = c.call("record.start", streams=["depth"], note="the runner reads this at once")["result"]
        path = Path(started["path"])
        self.assertTrue(path.is_absolute())
        self.assertEqual((path.name, path.parent.resolve()), (started["name"], self.folder.resolve()))
        with open(path, "rb") as f:  # no wait: the answer is the signal, the recording is still going; the file has no footer yet, so the stream is read
            meta = {}
            try:
                for r in StreamReader(f, skip_magic=False, emit_chunks=False).records:
                    if isinstance(r, Metadata):
                        meta[r.name] = r.metadata
            except McapError:  # the chunk being written has no end yet: the records before it were read
                pass
        self.assertEqual(meta["outpost.recording"]["note"], "the runner reads this at once")
        self.assertEqual(json.loads(meta["outpost.recording"]["streams"]), ["depth"])
        c.call("record.stop")

    def test_a_frame_is_readable_from_the_growing_file_within_the_bound_of_its_arrival(self):
        """A follower reads the file as it is written: each message's lag from its arrival (the log time, the host's clock) to the first poll
        that sees it. The bound is 0.5 s; the test allows 1 s for scheduling on a loaded machine."""
        c = self.controller(("color",))
        c.call("record.start", streams=["color"], decimate_hz=1)
        (path,) = self.files()
        seen, lags = set(), []
        deadline = time.monotonic() + 4.5
        while time.monotonic() < deadline:
            with open(path, "rb") as f:
                data = f.read()
            got_ns = time.time_ns()
            try:
                for rec in StreamReader(io.BytesIO(data), skip_magic=False, emit_chunks=False, validate_crcs=False).records:
                    if isinstance(rec, Message) and rec.log_time not in seen:
                        seen.add(rec.log_time)
                        lags.append((got_ns - rec.log_time) / 1e9)
            except Exception:  # the chunk being written has no end yet: what came before it was read
                pass
            time.sleep(0.02)
        c.call("record.stop")
        self.assertGreaterEqual(len(lags), 6, "frames and the 0.5 s ticks should have been seen while recording")
        self.assertLess(max(lags), 1.0, f"lags {sorted(lags)[-3:]}")

    def test_the_full_stream_when_asked(self):
        c = self.controller(("depth",))
        c.call("record.start", streams=["depth"], decimate_hz=0)
        time.sleep(1.2)
        c.call("record.stop")
        _, meta, times = read(self.files()[0])
        self.assertEqual(meta["outpost.recording"]["decimate_hz"], "full")
        self.assertGreater(len(times["/cam/depth"]), 20)  # the fake runs at 30 fps: a few a second would be 6

    def test_the_settings_in_force_are_the_ones_applied(self):
        c = self.controller(("depth",))
        c.call("settings.apply", settings={"fake.noise_mm": 8.0})
        c.call("record.start", streams=["depth"])
        time.sleep(0.3)
        c.call("record.stop")
        self.assertEqual(json.loads(read(self.files()[0])[1]["outpost.recording"]["settings"])["fake.noise_mm"], 8.0)

    def test_the_cap_ends_it_cleanly_and_the_status_says_why(self):
        c = self.controller(("depth",))
        c.call("record.start", streams=["depth"], max_s=1)
        status = self.wait_for(c, lambda s: not s["recording"])
        self.assertEqual(status["last"]["reason"], "cap")
        self.assertIn("duration cap", status["last"]["why"])
        _, meta, times = read(self.files()[0])  # finished: a footer and a summary
        self.assertEqual(meta["outpost.recording.end"]["reason"], "cap")
        self.assertTrue(0.8 <= float(meta["outpost.recording.end"]["duration_s"]) <= 2.0)
        self.assertIn("/cam/depth", times)

    def test_the_cap_is_300_seconds_at_most_and_the_default(self):
        c = self.controller(("depth",))
        err = c.call("record.start", streams=["depth"], max_s=301)["error"]
        self.assertEqual(err["code"], -32602)
        self.assertIn("300", err["message"])
        self.assertEqual(recorder.MAX_S, 300.0)
        self.assertEqual(c.call("record.start", streams=["depth"])["result"]["cap_s"], 300.0)
        for bad in ({"max_s": 0}, {"max_s": "5"}, {"decimate_hz": -1}, {"note": 5}):
            self.assertEqual(c.call("record.start", streams=["depth"], **bad)["error"]["code"], -32602, bad)

    def test_a_second_recording_and_a_stop_with_none_are_refused(self):
        c = self.controller(("depth",))
        self.assertEqual(c.call("record.stop")["error"]["data"]["code"], "not_recording")
        c.call("record.start", streams=["depth"])
        self.assertEqual(c.call("record.start", streams=["depth"])["error"]["data"]["code"], "already_recording")
        c.call("record.stop")
        c.call("record.start", streams=["depth"])  # and again after a stop, in the same second: a second file, the first never overwritten
        c.call("record.stop")
        self.assertEqual(len(self.files()), 2)
        self.assertEqual(len({p.name for p in self.files()}), 2)

    def test_only_streams_that_run_are_recorded(self):
        c = self.controller(("depth",))
        self.assertEqual(c.call("record.start", streams=["color"])["error"]["data"]["code"], "not_running")
        self.assertEqual(c.call("record.start", streams=["nope"])["error"]["code"], -32602)
        self.assertEqual(c.call("record.start", streams=[])["error"]["code"], -32602)

    def test_stopping_the_recorded_stream_ends_the_recording(self):
        c = self.controller()
        c.call("record.start", streams=["depth", "color"])
        c.call("streams.stop", names=["color"])
        status = self.wait_for(c, lambda s: not s["recording"], 4)
        self.assertEqual(status["last"]["reason"], "streams_stopped")
        self.assertEqual(len(self.files()), 1)

    def test_closing_the_reader_finishes_the_file(self):
        c = self.controller(("depth",))
        c.call("record.start", streams=["depth"])
        time.sleep(0.4)
        self.reader.recorder.close()
        _, meta, _ = read(self.files()[0])
        self.assertEqual(meta["outpost.recording.end"]["reason"], "reader_closed")


class TestControllerRule(RecorderCase):
    def test_record_start_stop_and_snapshot_need_the_controller_and_status_list_read_do_not(self):
        holder, other = self.controller(("depth",)), self.client()
        for method, params in (("record.start", {"streams": ["depth"]}), ("record.stop", {}), ("snapshot", {"streams": ["depth"]})):
            self.assertEqual(other.call(method, **params)["error"]["data"]["code"], "not_controller", method)
        holder.call("record.start", streams=["depth"])
        status = other.call("record.status")["result"]
        self.assertTrue(status["recording"])
        self.assertEqual(other.call("record.list")["result"]["recordings"][0]["recording"], True)
        self.assertEqual(other.call("record.stop")["error"]["data"]["code"], "not_controller")  # a reader of the status cannot end it
        holder.call("record.stop")
        self.assertEqual(len(other.call("record.list")["result"]["recordings"]), 1)
        self.assertEqual(other.call("record.read", name=self.files()[0].name, offset=0, length=8)["error"]["code"], -32601)  # the bytes are the recordings server's, not the seam's


class TestFreeSpace(RecorderCase):
    def build(self, **args):
        self.free = 10**12
        super().build(min_free_bytes=1000, disk_usage=lambda p: SimpleNamespace(free=self.free), **args)

    def test_a_recording_stops_cleanly_when_free_space_falls_under_the_minimum(self):
        c = self.controller(("depth",))
        self.assertEqual(c.call("record.start", streams=["depth"])["result"]["min_free_bytes"], 1000)
        time.sleep(0.5)
        self.free = 999
        status = self.wait_for(c, lambda s: not s["recording"], 4)
        self.assertEqual(status["last"]["reason"], "low_disk")
        self.assertIn("free space", status["last"]["why"])
        _, meta, times = read(self.files()[0])  # a finished file, not a cut one
        self.assertEqual(meta["outpost.recording.end"]["reason"], "low_disk")
        self.assertIn("/cam/depth", times)

    def test_a_recording_is_refused_at_the_start_when_free_space_is_under_the_minimum(self):
        c = self.controller(("depth",))
        time.sleep(0.4)  # a frame, so that only the disk is in the way of a snapshot
        self.free = 999
        err = c.call("record.start", streams=["depth"])["error"]
        self.assertEqual((err["code"], err["data"]["code"]), (-32000, "low_disk"))
        self.assertEqual(c.call("snapshot", streams=["depth"])["error"]["data"]["code"], "low_disk")
        self.assertEqual(self.files(), [])


class TestFolders(RecorderCase):
    def build(self, **args):
        pass  # each test builds the reader it needs

    def start_one(self):
        c = self.controller(("depth",))
        c.call("record.start", streams=["depth"])
        time.sleep(0.3)
        return c

    def test_a_folder_that_was_set_and_does_not_exist_is_reported_and_not_created(self):
        missing = self.tmp / "unplugged" / "recordings"
        super().build(recordings=missing)
        c = self.controller(("depth",))
        for method, params in (("record.start", {"streams": ["depth"]}), ("snapshot", {"streams": ["depth"]})):
            err = c.call(method, **params)["error"]
            self.assertEqual((err["code"], err["data"]["code"]), (-32000, "no_such_folder"), method)
            self.assertIn(str(missing), err["message"])
            self.assertIn("does not exist", err["message"])
        self.assertEqual(c.call("record.list")["error"]["data"]["code"], "no_such_folder")
        self.assertFalse(missing.exists())
        self.assertFalse(missing.parent.exists())
        status = c.call("record.status")["result"]
        self.assertEqual((status["folder"], status["folder_set"], status["folder_exists"]), (str(missing), True, False))

    def test_the_default_folder_is_created_in_the_state_folder(self):
        state = self.tmp / "state"
        super().build(recordings=None, state=state)
        self.assertFalse((state / "recordings").exists())
        c = self.controller(("depth",))
        self.assertEqual(c.call("record.list")["result"], {"folder": str(state / "recordings"), "recordings": []})
        c.call("record.start", streams=["depth"])
        time.sleep(0.3)
        c.call("record.stop")
        self.assertEqual(len(list((state / "recordings").glob("cam-*.mcap"))), 1)

    def test_with_no_state_the_platforms_per_user_folder_is_the_default(self):
        with mock.patch.dict(os.environ, {"XDG_STATE_HOME": str(self.tmp / "xdg")}), mock.patch.object(recorder.sys, "platform", "linux"):
            self.assertEqual(recorder.default_state_folder(), self.tmp / "xdg" / "outpost")
            super().build(recordings=None)
            self.assertEqual(self.reader.recorder.folder, self.tmp / "xdg" / "outpost" / "recordings")
        with mock.patch.dict(os.environ, clear=True), mock.patch.object(recorder.sys, "platform", "linux"), mock.patch.object(recorder.Path, "home", return_value=self.tmp / "home"):
            self.assertEqual(recorder.default_state_folder(), self.tmp / "home" / ".local" / "state" / "outpost")
        with mock.patch.object(recorder.sys, "platform", "darwin"), mock.patch.object(recorder.Path, "home", return_value=self.tmp / "home"):
            self.assertEqual(recorder.default_state_folder(), self.tmp / "home" / "Library" / "Application Support" / "outpost")

    def test_a_set_folder_is_used_as_it_is_with_no_recordings_subfolder(self):
        super().build(recordings=self.folder, state=self.tmp / "state")
        self.start_one().call("record.stop")
        self.assertEqual(len(self.files()), 1)
        self.assertFalse((self.tmp / "state").exists())


class TestSnapshot(RecorderCase):
    def test_a_snapshot_is_one_message_for_each_channel_with_the_same_header(self):
        c = self.controller()
        time.sleep(0.8)  # a frame of each stream, and a tick for the stats
        out = c.call("snapshot", streams=["depth", "color"])["result"]
        self.assertEqual(out["streams"], ["depth", "color"])
        (path,) = self.files()
        self.assertEqual(path.name, out["name"])
        self.assertRegex(path.name, r"^cam-\d{8}T\d{6}Z\.mcap$")
        summary, meta, times = read(path)
        self.assertEqual({t: len(v) for t, v in times.items()}, {"/cam/depth": 1, "/cam/color": 1, "/cam/calibration": 2, "/cam/stats": 1})  # one calibration message for each image stream
        head = meta["outpost.recording"]
        self.assertEqual((head["kind"], head["unit.serial"], head["calibration.sha256"]), ("snapshot", "FAKE0001", c.call("calibration.read")["result"]["sha256"]))
        self.assertEqual(meta["outpost.recording.end"]["reason"], "snapshot")
        again = c.call("snapshot", streams=["depth"])["result"]
        self.assertNotEqual(again["name"], out["name"])  # never overwritten
        listed = {r["name"]: r for r in c.call("record.list")["result"]["recordings"]}
        self.assertEqual({r["kind"] for r in listed.values()}, {"snapshot"})

    def test_a_snapshot_during_a_recording_and_of_a_stream_that_does_not_run(self):
        c = self.controller(("depth",))
        c.call("record.start", streams=["depth"])
        time.sleep(0.5)
        self.assertEqual(c.call("snapshot", streams=["depth"])["result"]["streams"], ["depth"])
        self.assertEqual(c.call("snapshot", streams=["color"])["error"]["data"]["code"], "not_running")
        self.assertEqual(c.call("snapshot", streams="depth")["error"]["code"], -32602)
        c.call("record.stop")
        self.assertEqual(len(self.files()), 2)


class TestListAndRead(RecorderCase):
    def test_the_listing_gives_name_size_duration_streams_created_and_note(self):
        c = self.controller()
        c.call("record.start", streams=["depth", "color"], note="first")
        time.sleep(1.2)
        c.call("record.stop")
        (path,) = self.files()
        (self.folder / "notes.txt").write_text("not a recording")
        (self.folder / "broken.mcap").write_bytes(b"not mcap at all, and long enough to pass for a header" * 3)
        out = c.call("record.list")["result"]
        self.assertEqual(out["folder"], str(self.folder))
        by = {r["name"]: r for r in out["recordings"]}
        self.assertEqual(set(by), {path.name, "broken.mcap"})
        row = by[path.name]
        self.assertEqual((row["bytes"], row["streams"], row["note"], row["kind"], row["serial"], row["reason"]),
                         (path.stat().st_size, ["depth", "color"], "first", "record", "FAKE0001", "stopped"))
        self.assertTrue(0.8 <= row["duration_s"] <= 2.0, row["duration_s"])
        self.assertRegex(row["created"], r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}\.\d{3}\+00:00$")
        self.assertIn("error", by["broken.mcap"])  # listed with why, not hidden

    def test_a_recording_path_is_a_finished_regular_file_of_the_folder_and_nothing_else(self):
        c = self.controller(("depth",))
        name = c.call("record.start", streams=["depth"])["result"]["name"]
        rec = self.reader.recorder
        with self.assertRaises(recorder.Refused) as e:
            rec.recording_path(name)
        self.assertEqual(e.exception.code, "recording_in_progress")
        c.call("record.stop")
        path = self.files()[0]
        self.assertEqual(rec.recording_path(path.name), path)
        for bad in ("../x.mcap", "/etc/passwd", "cam.txt", "a/b.mcap", ".hidden.mcap", "", "absent.mcap"):
            with self.subTest(bad), self.assertRaises(recorder.Refused) as e:
                rec.recording_path(bad)
            self.assertEqual(e.exception.code, "no_such_recording")

    def test_a_symlink_in_the_folder_is_neither_served_nor_listed_whether_it_points_outside_or_inside(self):
        c = self.controller(("depth",))
        c.call("record.start", streams=["depth"])
        time.sleep(0.4)
        c.call("record.stop")
        real = self.files()[0]
        outside = self.tmp / "elsewhere.mcap"
        outside.write_bytes(real.read_bytes())
        (self.folder / "out.mcap").symlink_to(outside)
        (self.folder / "in.mcap").symlink_to(real)
        for name in ("out.mcap", "in.mcap"):
            with self.assertRaises(recorder.Refused, msg=name):
                self.reader.recorder.recording_path(name)
        self.assertEqual({r["name"] for r in c.call("record.list")["result"]["recordings"]}, {real.name})
        self.assertEqual(self.reader.recorder.recording_path(real.name), real)


class TestStopNeverBlocks(RecorderCase):
    """A writer that is stuck (a disk that hangs) with a full queue must not hold the control handler, and with it the controller."""

    def stuck_writer(self):
        gate = threading.Event()
        self.addCleanup(gate.set)
        real = self.reader.recorder._write
        self.reader.recorder._write = lambda s, item: (gate.wait(30), real(s, item))[1]
        return gate

    def full_queue(self, c):
        c.call("record.start", streams=["depth"], decimate_hz=0)
        s = self.reader.recorder._session
        deadline = time.monotonic() + 5
        while not s.q.full():
            self.assertLess(time.monotonic(), deadline, "the queue never filled")
            time.sleep(0.01)

    def test_stop_returns_with_the_writer_stuck_and_the_queue_full_and_the_controller_is_free_again(self):
        self.stuck_writer()
        with mock.patch.object(recorder, "STOP_WAIT_S", 0.3):
            c = self.controller(("depth",))
            self.full_queue(c)
            t0 = time.monotonic()
            reply = c.call("record.stop")
            self.assertLess(time.monotonic() - t0, 1.0)
            self.assertIn("result", reply)
            c.call("controller.release")
            other = self.client()
            self.assertEqual(other.call("controller.acquire")["result"], {"controller": True})

    def test_closing_the_reader_does_not_hang_on_a_stuck_writer(self):
        self.stuck_writer()
        with mock.patch.object(recorder, "STOP_WAIT_S", 0.3):
            c = self.controller(("depth",))
            self.full_queue(c)
            t0 = time.monotonic()
            self.reader.recorder.close()
            self.assertLess(time.monotonic() - t0, 1.0)

    def test_a_working_writer_still_ends_cleanly(self):
        c = self.controller(("depth",))
        c.call("record.start", streams=["depth"], decimate_hz=0)
        status = c.call("record.stop")["result"]
        self.assertFalse(status["recording"])
        self.assertEqual(status["last"]["reason"], "stopped")


if __name__ == "__main__":
    unittest.main()
