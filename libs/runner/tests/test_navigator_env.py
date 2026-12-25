"""The navigator's environment is an allowlist (ADR-0022, AGENTS.md rule 2): a canary for every secret name and pattern set in the runner's
environment is absent from `navigator_env()`, and every name a navigator legitimately reads is present. Nothing starts.
Run: cd libs/runner && uv run python tests/test_navigator_env.py"""

import io
import os
import subprocess
import sys

from outpost_runner import remote
from runfile import parentwatch

failures = []


def check(name, cond, detail=""):
    print(("PASS " if cond else "FAIL ") + name + (f"  [{str(detail)[:300]}]" if detail else ""))
    if not cond:
        failures.append(name)


# the four names the denylist held (ADR-0022, ADR-0040 decision 11, ADR-0042's amendment of 2026-12-23): still never inherited
FORMER_DENYLIST = ("OUTPOST_INSTALLATION", "OUTPOST_TRUTH_TOKEN", "OUTPOST_HOST_TOKEN", "OUTPOST_SENSOR_TOKEN")

# names the operator's answers keep out until a run shows one is read (RFC-0053 Q8, Q10): the code that loads other code, and a folder no navigator reads
NOT_YET = ("PYTHONPATH", "LD_LIBRARY_PATH", "VIRTUAL_ENV", "OUTPOST_SCRATCH")
# the gateway's key-file variables (RFC-0052 section 3) and any other name of that prefix
GATEWAY = ("OUTPOST_MODELGATE_KEY_FILE_VISION", "OUTPOST_MODELGATE_KEY_FILE_PLANNING", "OUTPOST_MODELGATE_ANYTHING", "OUTPOST_MODELGATE_")

# what a navigator legitimately reads, with where
LEGITIMATE = {
    "PATH": "the interpreter's and its children's lookup (subprocess, uv)",
    "HOME": "Path.home(), ~ expansion; uv and the XDG fallbacks",
    "USER": "getpass.getuser", "LOGNAME": "getpass.getuser",
    "LANG": "locale, the interpreter's stdio encoding", "LC_ALL": "locale", "LC_CTYPE": "locale",
    "TZ": "time.localtime; run records' clock",
    "TERM": "the child's tty capability",
    "TMPDIR": "tempfile.gettempdir (the navigator's working files)", "TEMP": "tempfile", "TMP": "tempfile",
    "PYTHONHASHSEED": "the interpreter", "PYTHONUNBUFFERED": "the interpreter's stdout, the payload.log",
    "PYTHONDONTWRITEBYTECODE": "the interpreter", "PYTHONIOENCODING": "the interpreter",
    "UV_CACHE_DIR": "uv", "UV_PROJECT_ENVIRONMENT": "uv",
    "XDG_RUNTIME_DIR": "the user's runtime folder", "XDG_CACHE_HOME": "caches", "XDG_CONFIG_HOME": "config", "XDG_DATA_HOME": "data",
    "OMP_NUM_THREADS": "numpy's BLAS", "OPENBLAS_NUM_THREADS": "numpy's BLAS", "MKL_NUM_THREADS": "numpy's BLAS",
    "OUTPOST_SITES": "robots/duck/src/duck/robot.py:15: the duck navigator's memory between runs (duck.payload imports it)",
}

SECRETS = ("GEMINI_API_KEY", "GOOGLE_API_KEY", "OPENROUTER_API_KEY", "OPENAI_API_KEY", "ANTHROPIC_API_KEY", "HF_TOKEN", "GITHUB_TOKEN",
           "AWS_SECRET_ACCESS_KEY", "SOME_SERVICE_KEY", "SOME_SERVICE_TOKEN", "SOME_SERVICE_SECRET", "DB_PASSWORD", "lowercase_api_key",
           "SSH_AUTH_SOCK", *FORMER_DENYLIST)
CANARY = "canary-value-0123456789"

saved = dict(os.environ)
try:
    for k in list(os.environ):
        del os.environ[k]
    for n in LEGITIMATE:
        os.environ[n] = "value-of-" + n
    for n in SECRETS:
        os.environ[n] = CANARY
    for n in NOT_YET + GATEWAY:
        os.environ[n] = "value-of-" + n
    os.environ["UNRELATED_SETTING"] = "x"
    os.environ["UV_INDEX_URL"] = "https://user:pw@example.invalid/simple"        # a credential in a value, not in the name
    os.environ["UV_PUBLISH_TOKEN"] = CANARY                                       # an allowed prefix does not outrank the pattern
    log = io.StringIO()
    env = remote.navigator_env(log)

    for n in SECRETS:
        check(f"{n} is not inherited", n not in env)
    check("no value of the canary reaches the navigator", CANARY not in env.values())
    check("UV_PUBLISH_TOKEN (an allowed prefix, a secret pattern) is refused", "UV_PUBLISH_TOKEN" not in env)
    check("a credential in a value is refused", "UV_INDEX_URL" not in env)
    check("an unrelated name is not inherited", "UNRELATED_SETTING" not in env)
    for n in FORMER_DENYLIST:
        check(f"{n} (the denylist's) is not inherited", n not in env)
    for n, why in LEGITIMATE.items():
        check(f"{n} is inherited ({why})", env.get(n) == "value-of-" + n, env.get(n))
    for n in NOT_YET:
        check(f"{n} is not inherited (not allowlisted until a run shows it is read)", n not in env)
    for n in GATEWAY:
        check(f"{n} (the gateway's, by name and prefix) is not inherited", n not in env)
    line = log.getvalue()
    check("the log names what was left out", all(n in line for n in SECRETS + GATEWAY + NOT_YET + ("UNRELATED_SETTING", "UV_INDEX_URL")), line)
    check("the log holds no value", CANARY not in line and "value-of-" not in line and "user:pw" not in line, line)
    check("the log is one line", line.count("\n") == 1, line)
    check("a call with no log writes none and returns the same environment", remote.navigator_env() == env)
    check("the navigator is told its starter's pid", env.get(parentwatch.ENV) == str(os.getpid()), env.get(parentwatch.ENV))

    # the process itself: what a child started with this environment sees
    out = subprocess.run([sys.executable, "-c", "import os; print(sorted(os.environ))"], env=env, capture_output=True, text=True).stdout
    check("a child started with it holds no secret name", not any(n in out for n in ("GEMINI_API_KEY", "GOOGLE_API_KEY", "OPENROUTER_API_KEY", "OUTPOST_HOST_TOKEN")), out)
finally:
    os.environ.clear()
    os.environ.update(saved)

print()
print("NAVIGATOR ENV", "FAIL " + ", ".join(failures) if failures else "PASS")
raise SystemExit(1 if failures else 0)
