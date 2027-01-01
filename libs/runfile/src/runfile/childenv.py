"""The environment a program of ours starts with is an allowlist (RFC-0053 part 2, ADR-0022, AGENTS.md rule 2). A name is inherited only if it is listed here with a reason;
a secret pattern in the name outranks the list; a value that holds URL credentials is refused whatever its name. A denylist misses the next variable: an API key set in the
starter's environment reached every navigator. The navigator's `remote.navigator_env` and the evaluation host's `privatehost.program_env` both call `inherit`; so will the host
service's replace-env mode for the perception process (RFC-0053 3.3), and `outpost_host` imports nothing of the runner, which is why this is in `runfile`, beside `parentwatch`.
Standard library only.

    env, removed = childenv.inherit(os.environ)      # `removed`: the names left out, sorted; names only, never a value
"""

import re

# exact names, each with why a program needs it (the operator's answers Q8 to Q10 of RFC-0053: PYTHONPATH, VIRTUAL_ENV and LD_LIBRARY_PATH are not here until a run needs one)
EXACT = {
    "PATH": "the lookup of the interpreter's children and of `uv`",
    "HOME": "Path.home(), ~ expansion; uv's own folders",
    "USER": "getpass.getuser", "LOGNAME": "getpass.getuser",
    "LANG": "the locale and the interpreter's stdio encoding",
    "TZ": "time.localtime",
    "TERM": "a child's terminal capability",
    "TMPDIR": "tempfile.gettempdir: a program's working files follow it (Q10)", "TEMP": "tempfile (Q10)", "TMP": "tempfile (Q10)",
    "OMP_NUM_THREADS": "numpy's thread count (OpenMP)", "OPENBLAS_NUM_THREADS": "numpy's thread count (OpenBLAS)", "MKL_NUM_THREADS": "numpy's thread count (MKL)",
}

# the only prefix rules
PREFIXES = {
    "LC_": "the locale's categories",
    "PYTHON": "the interpreter's own switches (PYTHONUNBUFFERED, PYTHONHASHSEED, ...); PYTHONPATH is the exception below",
    "UV_": "uv's settings (UV_CACHE_DIR, ...); a secret among them (UV_PUBLISH_TOKEN) is refused by the pattern",
    "XDG_": "the user's folders (XDG_RUNTIME_DIR, XDG_CACHE_HOME, ...)",
}

# `OUTPOST_` has no prefix rule: a new OUTPOST_ variable is a secret or a path until someone says otherwise. Listed one by one, with where it is read.
OUTPOST = {
    "OUTPOST_EXIT_WITH_PARENT": "runfile/parentwatch.py: the starter's pid, set by the starter and never inherited (the function sets it)",
    "OUTPOST_EXIT_WITH_STARTER": "runfile/parentwatch.py: the same for a program started through `uv run`: the starter's pid and start time, taken out by the server that reads it",
    "OUTPOST_SITES": "robots/duck/src/duck/robot.py:15: the duck navigator's memory between runs; dropped, it falls back to a folder in the repository (Q9: one list for every navigator)",
}

# a name on an allowed prefix that is still not inherited
NOT_ALLOWED = {
    "PYTHONPATH": "how an environment loads other code (Q8): not until a run shows a navigator that fails without it",
}

# the names the gateway's key files travel in (RFC-0052 section 3): dropped by name and by prefix, whatever the list and the pattern say
GATEWAY_PREFIX = "OUTPOST_MODELGATE_"

SECRET = re.compile("KEY|TOKEN|SECRET|PASSW|CREDENTIAL|COOKIE|AUTH", re.IGNORECASE)
URL_CREDENTIALS = re.compile(r"[A-Za-z][A-Za-z0-9+.-]*://[^/\s:@]+:[^/\s@]*@")


def allowed(name: str, extra: tuple = ()) -> bool:
    """Whether `name` is on the list (before the secret pattern and the value are looked at); `extra` is more exact names, for a starter that needs them."""
    if name in NOT_ALLOWED or name.startswith(GATEWAY_PREFIX):
        return False
    return name in EXACT or name in OUTPOST or name in extra or any(name.startswith(p) for p in PREFIXES)


def inherit(environ, extra: tuple = (), drop: tuple = ()) -> tuple:
    """(the environment a program starts with, the names left out, sorted). `extra`: more exact names a starter lists with its own reason; `drop`: names left out even if listed."""
    env, removed = {}, []
    for name, value in environ.items():
        if name in drop or not allowed(name, extra) or SECRET.search(name) or URL_CREDENTIALS.search(value):
            removed.append(name)
        else:
            env[name] = value
    return env, sorted(removed)


def removed_line(removed: list) -> str:
    """The one log line of a start: the names left out, never their values."""
    return f"environment allowlist (RFC-0053): {len(removed)} names not inherited: {', '.join(removed) if removed else 'none'}"


# the programs a host service starts (the evaluation's private host, a test's stack: the host service, the Observatory, Mission Control) need more than a navigator: the simulator
# lock's names (they run under the lock their starter holds; without HELD the service would wait for it), and not the runner's own uv project, which is not theirs
HOST_SERVICE_NAMES = ("OUTPOST_SIM_LOCK", "OUTPOST_SIM_LOCK_HELD", "OUTPOST_SIM_LOCK_TIMEOUT")
HOST_SERVICE_DROP = ("UV_PROJECT_ENVIRONMENT",)


def service_env(environ, log=None) -> dict:
    """The environment for a host service and the programs a test or an evaluation starts beside it: `inherit` with the lock's names, less the starter's uv project. `log`, an open
    file, gets `removed_line`."""
    env, removed = inherit(environ, extra=HOST_SERVICE_NAMES, drop=HOST_SERVICE_DROP)
    if log is not None:
        print(removed_line(removed), file=log, flush=True)
    return env


# the one gateway name the perception process is given (RFC-0053 3.3, RFC-0052 section 3): the vision segment's key file, a path and never the key; the other segments' (the language
# proxy's, planning's) never reach it
VISION_KEY_FILE = GATEWAY_PREFIX + "KEY_FILE_VISION"


def perception_env(environ, log=None) -> dict:
    """The environment the perception process starts with, and only that (the host service's replace-env mode, RFC-0053 3.3): `inherit`'s allowlist (the interpreter's and the system's names;
    not the installation, the truth's, the host service's or the sensor reader's token, not the other segments' key files) and the vision key file's path when `environ` has it.
    `log`, an open file, gets `removed_line`."""
    env, removed = inherit(environ)
    if log is not None:
        print(removed_line(removed), file=log, flush=True)
    if environ.get(VISION_KEY_FILE):
        env[VISION_KEY_FILE] = environ[VISION_KEY_FILE]
    return env
