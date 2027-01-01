"""runfile.parentwatch: the watch reads its parent's pid and takes it out of the process's environment, so a process the navigator starts does not inherit a
parent's pid that is not its own (it would end at once); it ends the process when the parent changes. The last
test starts small Python programs of its own, one behind another as `uv run` puts them.
Run: cd libs/runfile && uv run python tests/test_parentwatch.py"""

import os
import signal
import subprocess
import sys
import time
import unittest

from runfile import parentwatch as pw


class ParentWatch(unittest.TestCase):
    def tearDown(self):
        os.environ.pop(pw.ENV, None)
        os.environ.pop(pw.STARTER_ENV, None)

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

    def test_another_process_with_the_starters_pid_is_not_the_starter(self):
        seen = []
        t = pw.start_from_env(env={pw.STARTER_ENV: f"{os.getpid()}:1"}, kill=lambda pid, sig: seen.append(sig), die=lambda code: seen.append(("exit", code)), sleep=lambda s: None)
        t.join(2)
        self.assertEqual(seen, [signal.SIGTERM, ("exit", 1)])

    def test_a_server_behind_another_program_ends_with_its_starter(self):
        server = ("import os, time; from runfile import parentwatch as p; p.start_from_env(poll_s=0.05); "
                  "print(os.getpid(), p.STARTER_ENV in os.environ, flush=True); time.sleep(60)")
        between = f"import subprocess, sys; subprocess.run([sys.executable, '-c', {server!r}])"
        starter = ("import os, subprocess, sys, time; from runfile import parentwatch as p; "
                   f"subprocess.Popen([sys.executable, '-c', {between!r}], env=dict(os.environ, **p.of_this_process()), start_new_session=True); time.sleep(60)")
        first = subprocess.Popen([sys.executable, "-c", starter], stdout=subprocess.PIPE, text=True)
        pid, held = first.stdout.readline().split()
        try:
            self.assertEqual(held, "False", "a program the server starts would be told too")
            time.sleep(0.5)
            self.assertIsNotNone(pw.started_at(int(pid)), "it ended while its starter lived")
            first.kill()
            first.wait()
            end = time.monotonic() + 10
            while pw.started_at(int(pid)) is not None and time.monotonic() < end:
                time.sleep(0.05)
            self.assertIsNone(pw.started_at(int(pid)), "it outlived its starter")
        finally:
            first.kill()
            first.stdout.close()
            if pw.started_at(int(pid)) is not None:
                os.kill(int(pid), signal.SIGKILL)


if __name__ == "__main__":
    unittest.main()
