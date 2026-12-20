"""runfile.parentwatch: the watch reads its parent's pid and takes it out of the process's environment, so a process the navigator starts does not inherit a
parent's pid that is not its own (it would end at once); it ends the process when the parent changes. No process is started.
Run: cd libs/runfile && uv run python tests/test_parentwatch.py"""

import os
import signal
import time
import unittest

from runfile import parentwatch as pw


class ParentWatch(unittest.TestCase):
    def tearDown(self):
        os.environ.pop(pw.ENV, None)

    def test_not_told_not_watched(self):
        os.environ.pop(pw.ENV, None)
        self.assertIsNone(pw.start_from_env())

    def test_the_pid_is_not_inherited(self):
        os.environ[pw.ENV] = str(os.getppid())
        t = pw.start_from_env(sleep=lambda s: time.sleep(0.01))
        self.assertIsNotNone(t)
        self.assertFalse(pw.ENV in os.environ, "the parent's pid is still in the environment")

    def test_a_changed_parent_ends_the_process(self):
        seen, parents = [], iter([7, 7, 1])
        t = pw.start_from_env(env={pw.ENV: "7"}, getppid=lambda: next(parents), kill=lambda pid, sig: seen.append(sig),
                              die=lambda code: seen.append(("exit", code)), sleep=lambda s: None)
        t.join(2)
        self.assertEqual(seen, [signal.SIGTERM, ("exit", 1)])


if __name__ == "__main__":
    unittest.main()
