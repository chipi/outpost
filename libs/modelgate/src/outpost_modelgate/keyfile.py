"""RFC-0052 section 3: a helper that reads a key file, for a caller (the perception process, the Workshop's server, the
proxy). The call path never uses it: nothing else in this package imports it, and `Gateway.call` takes the key as an
argument and reads neither the environment nor a file for one."""

import os
import stat


class KeyFileError(Exception):
    """The message never holds the key."""


def read_key_file(path) -> str:
    path = os.fspath(path)
    if not os.path.isabs(path):
        raise KeyFileError("the key file's path must be absolute")
    try:
        fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW)
    except OSError as e:
        raise KeyFileError(f"cannot open the key file: {e.strerror}") from None
    try:
        st = os.fstat(fd)
        if not stat.S_ISREG(st.st_mode):
            raise KeyFileError("the key file is not a regular file")
        if st.st_mode & 0o077:
            raise KeyFileError(f"the key file is group- or world-accessible (mode {st.st_mode & 0o777:04o}); it must be 0600")
        if st.st_uid != os.geteuid():
            raise KeyFileError("the key file is not owned by the user running this process")
        raw = b""
        while True:
            chunk = os.read(fd, 4096)
            if not chunk:
                break
            raw += chunk
            if len(raw) > 4096:
                raise KeyFileError("the key file is far larger than a key")
    except OSError as e:
        raise KeyFileError(f"cannot read the key file: {e.strerror}") from None
    finally:
        os.close(fd)
    try:
        text = raw.decode("ascii")
    except UnicodeDecodeError:
        raise KeyFileError("the key file is not ASCII") from None
    key = text[:-1] if text.endswith("\n") else text
    if not key or any(c.isspace() or not c.isprintable() for c in key):
        raise KeyFileError("the key file holds the key and a trailing newline, nothing else")
    return key
