"""RFC-0052 section 3: a helper that reads a key file, for a caller (the perception process, the Workshop's server, the
proxy). The call path never uses it: nothing else in this package imports it, and `Gateway.call` takes the key as an
argument and reads neither the environment nor a file for one."""

import os
import stat


class KeyFileError(Exception):
    """The message never holds the key."""


def read_key_file(path, var=None) -> str:
    """The key in a mode-0600 file of the caller's: the whole file when `var` is None, else the value of that variable in an
    env-format file (`NAME=value` lines, `#` comments, an optional `export `, one pair of quotes), which may hold others."""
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
    if var is not None:
        return _from_env(text, var)
    key = text[:-1] if text.endswith("\n") else text
    if not key or any(c.isspace() or not c.isprintable() for c in key):
        raise KeyFileError("the key file holds the key and a trailing newline, nothing else")
    return key


def _from_env(text, var):
    found = []
    for line in text.splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        name, value = line.split("=", 1)
        name = name.strip()
        if name.startswith("export "):
            name = name[7:].strip()
        if name == var:
            value = value.strip()
            if len(value) >= 2 and value[0] == value[-1] and value[0] in "\"'":
                value = value[1:-1]
            found.append(value)
    if len(found) != 1:
        raise KeyFileError(f"the key file has {'no' if not found else 'more than one'} line for {var}")
    key = found[0]
    if not key or any(c.isspace() or not c.isprintable() for c in key):
        raise KeyFileError(f"the value of {var} is empty or holds a space or a character a header cannot carry")
    return key
