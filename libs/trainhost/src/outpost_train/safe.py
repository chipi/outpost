"""Reading what a recipe left behind (RFC-0057 step 5, the run-as design): the recipe runs as another user and can put anything in its folders, so the service reads them with
descriptors, never with a path that a link could redirect.

`open_dir(base, *parts)` opens `base` (the configured work folder, which the operator named) and then each part with O_DIRECTORY | O_NOFOLLOW through the descriptor before it, so a
symlinked `src` or `out_dir` is refused and not followed. `regular(dirfd)` names the regular files of a folder (a link, a FIFO, a socket, a device or a folder is not one).
`read(dirfd, name, limit)` opens with O_NOFOLLOW | O_NONBLOCK (a FIFO cannot block the service), checks S_ISREG on the descriptor, reads at most `limit` bytes and checks the
descriptor again afterwards: the same file, the size it was read at. Any refusal is an `Unsafe` with a code: `unsafe_path`, `not_regular`, `unreadable`, `missing`, `too_large`, `changed`.
Standard library only."""

import errno
import os
import stat
from pathlib import Path

DIR_FLAGS = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW
MAX_FILE = 2 << 30


class Unsafe(Exception):
    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code, self.message = code, message


def _refuse(e: OSError, what: str) -> Unsafe:
    if e.errno in (errno.ELOOP, errno.ENOTDIR, errno.EMLINK):
        return Unsafe("unsafe_path", f"{what} is a link or not a folder: it is not followed")
    if e.errno in (errno.EACCES, errno.EPERM):
        return Unsafe("unreadable", f"{what} cannot be read by the service (permission denied)")
    if e.errno == errno.ENOENT:
        return Unsafe("missing", f"{what} is not there")
    return Unsafe("unreadable", f"{what}: {e.strerror}")


def open_dir(base, *parts) -> int:
    """A descriptor of base/part/part..., each part opened with O_NOFOLLOW from the one before. The caller closes it."""
    try:
        fd = os.open(os.fspath(base), os.O_RDONLY | os.O_DIRECTORY)
    except OSError as e:
        raise _refuse(e, str(base)) from None
    walked = Path(base)
    for part in (p for chunk in parts for p in Path(chunk).parts):
        if part in ("", ".", ".."):
            os.close(fd)
            raise Unsafe("unsafe_path", f"{part!r} is not a plain folder name")
        walked = walked / part
        try:
            nxt = os.open(part, DIR_FLAGS, dir_fd=fd)
        except OSError as e:
            os.close(fd)
            raise _refuse(e, str(walked)) from None
        os.close(fd)
        fd = nxt
    return fd


def regular(dirfd: int) -> dict:
    """name -> lstat of each regular file in the folder, and nothing else."""
    out = {}
    for name in os.listdir(dirfd):
        try:
            st = os.stat(name, dir_fd=dirfd, follow_symlinks=False)
        except OSError:
            continue
        if stat.S_ISREG(st.st_mode):
            out[name] = st
    return out


def read(dirfd: int, name: str, limit: int = MAX_FILE, sink=None) -> bytes | int:
    """The file's bytes (at most `limit`), or, with `sink` (a writable binary file), the number of bytes copied to it."""
    try:
        fd = os.open(name, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=dirfd)
    except OSError as e:
        raise _refuse(e, name) from None
    try:
        before = os.fstat(fd)
        if not stat.S_ISREG(before.st_mode):
            raise Unsafe("not_regular", f"{name} is not a regular file")
        if before.st_size > limit:
            raise Unsafe("too_large", f"{name} is over {limit} bytes")
        chunks, total = [], 0
        while True:
            try:
                chunk = os.read(fd, 1 << 20)
            except OSError as e:
                raise _refuse(e, name) from None
            if not chunk:
                break
            total += len(chunk)
            if total > limit:
                raise Unsafe("too_large", f"{name} is over {limit} bytes")
            if sink is not None:
                sink.write(chunk)
            else:
                chunks.append(chunk)
        after = os.fstat(fd)
        try:
            named = os.stat(name, dir_fd=dirfd, follow_symlinks=False)
        except OSError:
            named = None
        if (after.st_dev, after.st_ino) != (before.st_dev, before.st_ino) or after.st_size != total or not stat.S_ISREG(after.st_mode) or named is None \
                or (named.st_dev, named.st_ino) != (before.st_dev, before.st_ino):
            raise Unsafe("changed", f"{name} changed while it was read (written to, replaced or removed)")
        return total if sink is not None else b"".join(chunks)
    finally:
        os.close(fd)
