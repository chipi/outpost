"""web/framepair.js: a held frame's colour picture and depth image are of the same moment when the live view shows such a pair soon enough. Found 2026-12-27: on a busy machine about one hold in ten
kept two frames 67 ms apart, and Find in 3D refused it (`frames_not_paired`)."""

import json
import shutil
import subprocess
import unittest
from pathlib import Path

WEB = Path(__file__).resolve().parents[1] / "src" / "outpost_workshop" / "web"

RUN = """
import { closestPair } from %s;
const out = [];
async function play(pairs) {   // each reading 15 ms after the last; the last pair stays
  let t = 0, i = 0, kept = 0;
  const read = () => { const k = Math.min(i++, pairs.length - 1), [colour, depth] = pairs[k]; return { colour, depth, keep: () => { kept++; return k; } }; };
  const got = await closestPair(read, { now: () => t, tick: async () => { t += 15; } });
  out.push({ got, ms: t, kept });
}
await play([[1.0, 1.0]]);
await play([[1.0, 1.067], [1.033, 1.067], [1.067, 1.067]]);
await play([[1.0, 1.033]]);
await play([[1.0, 1.2]]);
await play([[1.0, 1.1], [1.0, 1.05], [1.0, 1.3]]);
await play([[null, 1.0]]);
await play([[1.0, null]]);
console.log(JSON.stringify(out));
"""


@unittest.skipUnless(shutil.which("node"), "node is not installed")
class FramePair(unittest.TestCase):
    def test_the_closest_pair_is_kept_and_the_wait_is_bounded(self):
        r = subprocess.run(["node", "--input-type=module", "-e", RUN % json.dumps((WEB / "framepair.js").as_uri())], capture_output=True, text=True, timeout=60)
        self.assertEqual(r.returncode, 0, r.stderr)
        together, late, one_frame, never, closest, no_colour, no_depth = json.loads(r.stdout)
        self.assertEqual(together, {"got": 0, "ms": 0, "kept": 1}, "a pair of the same moment is kept at once")
        self.assertEqual(late["got"], 2, "two frames apart: it waits for the pair of the same moment")
        self.assertEqual((one_frame["got"], one_frame["ms"]), (0, 300), "one frame apart is kept, after a closer pair had 300 ms to come")
        self.assertEqual((never["got"], never["ms"]), (0, 3000), "never together: the wait ends, and the server says why it refuses")
        self.assertEqual(closest["got"], 1, "the closest pair seen is the one kept, not the last")
        self.assertEqual([no_colour["ms"], no_depth["ms"]], [0, 0], "a stream with no time: nothing to compare, no wait")


if __name__ == "__main__":
    unittest.main()
