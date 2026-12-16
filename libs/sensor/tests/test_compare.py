import time
import unittest

from outpost_sensor import compare

from test_control import ControlCase


def row(rows, key):
    return next(r for r in rows if r["key"] == key)


class TestVerdict(unittest.TestCase):
    """The tolerance table and the verdict of a difference: the reader's own, not a page's (ADR-0005)."""

    def n(self, key):
        return next(n for n in compare.NUMBERS if n.key == key)

    def test_a_change_within_the_tolerance_is_unchanged_and_one_beyond_it_has_a_direction(self):
        spread = self.n("spread")
        self.assertEqual(compare.verdict(spread, 2.0, 2.05, None, None)[1]["word"], "unchanged")
        self.assertEqual(compare.verdict(spread, 2.0, 8.0, None, None), (6.0, {"status": "warn", "word": "worse"}))
        self.assertEqual(compare.verdict(spread, 8.0, 2.0, None, None)[1], {"status": "ok", "word": "better"})

    def test_a_number_with_no_direction_only_changes(self):
        self.assertEqual(compare.verdict(self.n("mean"), 1000.0, 1001.0, {}, {})[1], {"status": "info", "word": "changed"})

    def test_a_missing_value_or_another_region_is_not_compared(self):
        self.assertEqual(compare.verdict(self.n("rate"), None, 30.0, None, None), (None, {"status": "unknown", "word": "not comparable"}))
        a, b = {"x0": 0, "y0": 0, "x1": 4, "y1": 4}, {"x0": 8, "y0": 8, "x1": 24, "y1": 24}
        self.assertEqual(compare.verdict(self.n("spread"), 2.0, 2.0, a, b)[1]["word"], "different region")
        self.assertEqual(compare.verdict(self.n("fill"), 91.0, 91.0, a, b)[1]["word"], "unchanged")  # a whole-frame number has no region

    def test_the_table_keys_are_the_ones_the_contract_lists(self):
        self.assertEqual([n.key for n in compare.NUMBERS], ["rate", "drops", "fill", "valid", "mean", "spread"])


class TestReaderCompare(ControlCase):
    def setUp(self):
        super().setUp()
        self.c = self.client()
        self.c.call("controller.acquire")
        self.c.call("streams.start", names=["depth"])
        self.c.call("stats.region", stream="depth", x0=30, y0=30, x1=50, y1=40)
        deadline = time.monotonic() + 10
        while time.monotonic() < deadline and self.c.call("stats.compare")["result"]["stream"] is None:
            time.sleep(0.05)

    def test_without_a_hold_the_rows_have_the_live_values_only(self):
        r = self.c.call("stats.compare")["result"]
        self.assertIsNone(r["held"])
        self.assertAlmostEqual(row(r["rows"], "fill")["live"], 91.6667, places=3)
        self.assertEqual({k: row(r["rows"], "fill")[k] for k in ("held", "difference", "verdict")}, {"held": None, "difference": None, "verdict": None})

    def test_a_hold_then_more_noise_is_worse_and_the_setting_that_changed_is_named(self):
        held = self.c.call("stats.hold")["result"]
        self.assertTrue(held["held"])
        self.c.call("settings.apply", settings={"fake.noise_mm": 8.0})
        deadline = time.monotonic() + 10
        while time.monotonic() < deadline:
            r = self.c.call("stats.compare")["result"]
            if row(r["rows"], "spread")["live"] and row(r["rows"], "spread")["live"] > 5:
                break
            time.sleep(0.05)
        spread = row(r["rows"], "spread")
        self.assertEqual(spread["verdict"], {"status": "warn", "word": "worse"})
        self.assertAlmostEqual(spread["difference"], spread["live"] - spread["held"])
        self.assertEqual(row(r["rows"], "fill")["verdict"]["word"], "unchanged")
        self.assertEqual(r["held"]["changed"], [{"name": "fake.noise_mm", "was": 2.0, "now": 8.0}])

    def test_another_region_than_the_held_one_is_not_compared_and_release_drops_the_hold(self):
        self.c.call("stats.hold")
        self.c.call("stats.region", stream="depth", x0=0, y0=0, x1=8, y1=8)
        r = self.c.call("stats.compare")["result"]
        self.assertEqual(row(r["rows"], "spread")["verdict"]["word"], "different region")
        self.c.call("stats.release")
        self.assertIsNone(self.c.call("stats.compare")["result"]["held"])

    def test_nothing_to_hold_before_a_depth_frame_and_the_hold_is_the_connections_own(self):
        other = self.client()
        self.assertIsNone(other.call("stats.compare")["result"]["held"])
        self.c.call("stats.hold")
        self.assertIsNone(other.call("stats.compare")["result"]["held"])
        self.c.call("streams.stop")
        self.assertEqual(self.c.call("stats.hold")["error"]["data"]["code"], "device_error")
        self.c.close()
        time.sleep(0.2)
        self.assertEqual(self.reader._held, {})


class TestContractTable(unittest.TestCase):
    def test_the_contracts_table_is_the_one_in_the_code(self):
        from pathlib import Path

        text = (Path(__file__).resolve().parents[1] / "CONTRACT.md").read_text()
        rows = [[c.strip(" `") for c in line.strip("|").split("|")] for line in text.split("## Comparing a held reading")[1].split("## The browser's face")[0].splitlines()
                if line.startswith("| `") and not line.startswith("| `key`")]
        direction = {1: "higher", -1: "lower", 0: "neither"}
        want = [[n.key, n.label, n.unit, str(n.digits), direction[n.better], f"{n.tol:g}", "the region" if n.region else "the stream"] for n in compare.NUMBERS]
        self.assertEqual(rows, want)
