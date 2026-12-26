"""What `fetch` reads is the recipe's, and the recipe runs as another user and can leave anything: it reads with descriptors and refuses what is not a plain file in a plain folder
(RFC-0057 step 5, the run-as design): a `src` or an `out_dir` that is a symlink, a FIFO where curves.json should be (it must not hang the service), a file with mode 000, and a file
that changes while it is read. Each is a coded refusal. The same walk is `safe.py`'s, tested on its own first.
Run: cd libs/trainhost && uv run python tests/test_fetch_hardening.py"""

import os
import shutil
import stat
import threading

from helpers import Checks, Lab, code
from outpost_train import safe

check = Checks("FETCH HARDENING")
tmp = Lab("trainhost-harden-")
lab = tmp


def refused(fn, *a, **kw):
    try:
        fn(*a, **kw)
        return None
    except safe.Unsafe as e:
        return e.code


base = lab.tmp / "walk"
(base / "real" / "src").mkdir(parents=True)
(base / "real" / "src" / "f.txt").write_text("hello")
os.symlink(base / "real", base / "linked")
os.symlink(base / "real" / "src" / "f.txt", base / "real" / "src" / "alias.txt")
os.mkfifo(base / "real" / "src" / "pipe")
os.write(os.open(base / "real" / "src" / "secret.txt", os.O_CREAT | os.O_WRONLY, 0o000), b"x")
fd = safe.open_dir(base, "real", "src")
files = safe.regular(fd)
check("regular(): a plain file only (not a link, not a FIFO)", sorted(files) == ["f.txt", "secret.txt"], sorted(files))
check("read(): a plain file's bytes", safe.read(fd, "f.txt") == b"hello")
check("read(): a symlink is not followed", refused(safe.read, fd, "alias.txt") == "unsafe_path")
check("read(): a FIFO is refused without waiting for a writer (O_NONBLOCK, S_ISREG)", refused(safe.read, fd, "pipe") == "not_regular")
check("read(): a file with mode 000 is `unreadable`" if os.geteuid() != 0 else "read(): (root reads anything: skipped)", os.geteuid() == 0 or refused(safe.read, fd, "secret.txt") == "unreadable")
check("read(): a file over the limit", refused(safe.read, fd, "f.txt", 3) == "too_large")
check("read(): a file that is not there", refused(safe.read, fd, "nope") == "missing")
os.close(fd)
check("open_dir(): a symlinked folder in the walk is refused", refused(safe.open_dir, base, "linked", "src") == "unsafe_path")
check("open_dir(): `..` and an empty part are refused", refused(safe.open_dir, base, "real", "..") == "unsafe_path")
check("open_dir(): a folder that is not there", refused(safe.open_dir, base, "real", "gone") == "missing")
check("open_dir(): a file where a folder should be", refused(safe.open_dir, base, "real", "src", "f.txt") == "unsafe_path")
fd = safe.open_dir(base, "real", "src")
grow = base / "real" / "src" / "grow.bin"
grow.write_bytes(b"a" * 100)


class Sink:
    """A sink that truncates the file under the reader once, after the first chunk: what a recipe still running could do."""
    def __init__(self):
        self.done = False

    def write(self, chunk):
        if not self.done:
            self.done = True
            os.truncate(grow, 10)


check("read(): a file truncated while it is read is `changed`", refused(safe.read, fd, "grow.bin", 1 << 20, Sink()) == "changed")
grow.write_bytes(b"a" * 100)


class Swap:
    """... or replaced by another file of the same name."""
    done = False

    def write(self, chunk):
        if not self.done:
            self.done = True
            os.rename(grow, base / "real" / "src" / "grow.old")
            (base / "real" / "src" / "grow.bin").write_bytes(b"c" * 100)


check("read(): a file replaced while it is read is `changed`", refused(safe.read, fd, "grow.bin", 1 << 20, Swap()) == "changed")
os.close(fd)

# through the service ------------------------------------------------------------------------------------------------------------------------------
job, folder = lab.bundle()
lab.submit(job, folder)
end = lab.wait(job.id)
src = lab.work / job.id / "src"
out = src / "out"
fetch = lambda: lab.call("POST", f"/jobs/{job.id}/fetch", {"approval": lab.approve(job, "fetch")})      # noqa: E731
st, b = fetch()
check("a clean run is fetched", end["state"] == "done" and st == 200, (st, b))

os.chmod(out / "curves.json", 0)
st, b = fetch()
check("a curves.json with mode 000: 409 `unreadable`" if os.geteuid() != 0 else "(root: skipped)", os.geteuid() == 0 or (st == 409 and code(b) == "unreadable"), (st, b))
os.chmod(out / "curves.json", 0o644)
os.rename(out / "curves.json", out / "curves.real")
os.mkfifo(out / "curves.json")
done = []
t = threading.Thread(target=lambda: done.append(fetch()), daemon=True)
t.start()
t.join(15)
check("a FIFO where curves.json should be: answered 409 no_curves, not a service that waits for a writer", done and done[0][0] == 409 and code(done[0][1]) == "no_curves", done)
os.unlink(out / "curves.json")
os.rename(out / "curves.real", out / "curves.json")
st, b = fetch()
check("... put back, it is fetched again", st == 200, (st, b))

os.rename(out, src / "out.real")
os.symlink(src / "out.real", out)
st, b = fetch()
check("an out_dir that is a symlink: 409 unsafe_path, nothing read through it", st == 409 and code(b) == "unsafe_path", (st, b))
os.unlink(out)
os.rename(src / "out.real", out)
elsewhere = lab.tmp / "elsewhere"
shutil.copytree(src, elsewhere, symlinks=True)
shutil.rmtree(src)
os.symlink(elsewhere, src)
st, b = fetch()
check("a src that is a symlink to a folder that has everything: 409 unsafe_path", st == 409 and code(b) == "unsafe_path", (st, b))
os.unlink(src)
shutil.copytree(elsewhere, src, symlinks=True)
st, b = fetch()
check("... and a real src is fetched", st == 200, (st, b))
lab.stop()
check.done()
