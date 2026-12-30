"""The robots registered on this machine (RFC-0022) and which profile file each runs here (phase 5 step 1). A robot is registered
by a registration file the installation names (`robots.<name>.registration`, the operator's decision a: nothing is installed into
Mission Control or the runner to add a robot), else by its package's module in the entry-point group `outpost.robots` (the
fallback for a packaged robot). Either way a robot reads as NAME, PROFILE (its own profile's path), PAYLOAD and NAVIGATOR_API
(commands), SIM (its simulator's files, or None). The runner (outpost_runner.robots) and Mission Control both find a robot by name here
and never import its navigator. Standard library and runfile only.

A registration file:

    {"registration": 1, "name": "duck", "profile": "profile.json",
     "payload": [".venv/bin/python", "-m", "duck.payload"],
     "navigator_api": [".venv/bin/python", "-m", "duck.nav.server"],
     "sim": "sim"}

Paths (the profile, sim, and a command's program when it is a relative path with a `/`) are relative to the file's folder.
`payload` and `navigator_api` are optional: a robot with no navigator (the NXT) leaves both out and reads as None. `tools` is optional: the robot's own
programs for the Observatory's verbs, by name (`record`, `rerun`, `replay`, `picture`, `world`), each a command like `payload` that the Observatory runs
with the verb's arguments (observatory.tools): it never imports them (ADR-0041 decision 4, B2-PLAN shape 4); a robot without one is refused with a reason. `placements` is where
the robot's software can run (RFC-0025 §3.8: "workstation" now; the Pi module adds more); omitted, it reads as an empty list.

`status` (`active` or `retired`) and `environments` are required (RFC-0046, CAT-5): one entry per environment the robot supports (a simulator's name, or `real`), each
`{"status": "draft"}` or `{"status": "verified", "verified": {at, by, commit, profile_sha256, check}}`, the rules `runfile.catalogstatus`'s. A registration without
them, or an environment without a status, is refused. `environment_states` reads each environment as `draft`, `verified` or `stale` (verified at another merged profile:
the profile of the variant the environment runs, `sim` for a simulator and `real` for `real`). `check` is a file beside the registration, written by
`make test-core-path VERIFY=1` (`runfile.verifyrun`); `python -m runfile.registry states <registration.json>...` prints the readings.

`image` is optional: a PNG beside the registration that pictures the robot (a still of its model, rendered once by scripts/robot_image.py), what Mission
Control shows in its robot list and on the robot's page. It is what the robot looks like, not a robot value (rule 1). Read as `IMAGE`: the path, or
None (no `image`, or its file is not there: a missing picture never refuses the robot). `called` and `does` are optional, for people: the robot's short
name ("Camera robot") and one line on what it does, shown with its picture and never read by a program. Read as `CALLED` and `DOES`, None when left out.
`parts` is optional too: the parts a person can see on the picture, each `{called, at: [x, y], sensor?, drive?}`: its word, where it is on the picture (from
0 to 1, from the top left), and what it reads (an id of the profile's `sensors`) or that it moves the robot. It is about the picture, never read by a
program; a sensor's mount stays the profile's. Read as `PARTS`, [] when left out."""

from __future__ import annotations

import copy
import json
import re
import sys
import types
from importlib.metadata import entry_points
from pathlib import Path

from runfile import catalogstatus, sensors

GROUP = "outpost.robots"
REGISTRATION = 1
REG_KEYS = {"registration", "name", "profile", "status", "environments", "payload", "navigator_api", "sim", "placements", "tools", "image", "called", "does", "parts"}
ENVIRONMENT_NAME = re.compile(r"[a-z0-9_-]+")


class ProfileSourceError(ValueError):
    """The installation names a profile for a robot that does not exist: the robot is refused, never run on another one."""


class RegistrationError(LookupError):
    """A registration file that is missing or does not describe the robot the installation names it for."""


def _part_ok(p) -> bool:
    """One part of the robot's picture: its word, where it is on the picture, and what it reads (`sensor`, an id of the profile's) or that it moves the robot (`drive`)."""
    return (isinstance(p, dict) and not set(p) - {"called", "at", "sensor", "drive"} and isinstance(p.get("called"), str) and 0 < len(p["called"].strip()) <= 24
            and isinstance(p.get("at"), list) and len(p["at"]) == 2 and all(isinstance(x, (int, float)) and not isinstance(x, bool) and 0 <= x <= 1 for x in p["at"])
            and ("sensor" not in p or (isinstance(p["sensor"], str) and bool(p["sensor"]))) and p.get("drive", True) is True)


def _inst(inst):
    if inst is False:
        from runfile import installation
        return installation.load(required=False)
    return inst


def _registered(inst) -> dict:
    """name -> registration file, for the robots the installation registers by file."""
    if inst is None:
        return {}
    return {name: r.registration for name, r in inst.robots.items() if r.registration is not None}


STAND_WHY = (f"{sensors.STAND!r} is not a robot's name: it is the first part of a Workshop recording's key (stand/<bench>/<run>), so a robot of that name "
             "would share its runs' keys; the operator's stand is not a robot (RFC-0042's amendment, A1)")


def load_registration(path: Path, name: str):
    """A registration file read as a robot (NAME, PROFILE, PAYLOAD, NAVIGATOR_API, SIM); RegistrationError naming the file and
    what is wrong, including a file that registers another name than the one it is named for."""
    path = Path(path)

    def bad(why: str) -> RegistrationError:
        return RegistrationError(f"{path}: {why}")

    if name == sensors.STAND:
        raise bad(STAND_WHY)

    try:
        d = json.loads(path.read_text())
    except FileNotFoundError:
        raise bad(f"no registration file (the installation names it for robot {name!r})") from None
    except json.JSONDecodeError as e:
        raise bad(f"not JSON ({e})") from None
    if not isinstance(d, dict):
        raise bad("not a JSON object")
    if "reader" in d:
        raise bad("'reader' is gone: a robot gets a sensor reader when its profile's `sensors.<id>` names a sensor page with a `driver` (RFC-0043's amendment of 2026-12-22, ADR-0042's second amendment of that date)")
    extra = set(d) - REG_KEYS
    if extra:
        raise bad(f"unknown keys {sorted(extra)} (known: {sorted(REG_KEYS)})")
    if d.get("registration") != REGISTRATION:
        raise bad(f"'registration' is {d.get('registration')!r}, this reader knows version {REGISTRATION}")
    if d.get("name") != name:
        raise bad(f"registers {d.get('name')!r}, but the installation names it for {name!r}")
    here = path.parent
    status, environments = _status(d, here, bad)

    def rel(v) -> Path:
        p = Path(v).expanduser()
        return p if p.is_absolute() else here / p

    if not (isinstance(d.get("profile"), str) and d["profile"]):
        raise bad("'profile' must be the path of the robot's profile")
    profile = rel(d["profile"])
    if not profile.is_file():
        raise bad(f"its profile {profile} does not exist")
    commands = {}
    for k in ("payload", "navigator_api"):
        c = d.get(k)
        if k not in d:
            commands[k] = None
            continue
        if not (isinstance(c, list) and c and all(isinstance(x, str) and x for x in c)):
            raise bad(f"'{k}' must be a command: a list of non-empty strings")
        prog = c[0]
        commands[k] = [str(rel(prog)) if "/" in prog else prog] + c[1:]
    tools = {}
    for tool, c in (d.get("tools") or {}).items():
        if not (isinstance(c, list) and c and all(isinstance(x, str) and x for x in c)):
            raise bad(f"tool {tool!r} must be a command: a list of non-empty strings")
        tools[tool] = [str(rel(c[0])) if "/" in c[0] else c[0]] + c[1:]
    sim = d.get("sim")
    if sim is not None and not (isinstance(sim, str) and sim):
        raise bad("'sim' must be the path of the robot's simulator files")
    placements = d.get("placements", [])
    if not (isinstance(placements, list) and all(isinstance(x, str) and x for x in placements)):
        raise bad("'placements' must be a list of non-empty names, like workstation")
    for k in ("called", "does"):
        if k in d and not (isinstance(d[k], str) and d[k].strip() and len(d[k]) <= 80 and "\n" not in d[k]):
            raise bad(f"'{k}' must be one line of words, at most 80 characters")
    parts = d.get("parts", [])
    if not (isinstance(parts, list) and all(_part_ok(p) for p in parts)):
        raise bad("'parts' must be a list of the picture's parts: {called, at: [x, y] from 0 to 1, sensor? or drive?}")
    image = None
    if "image" in d:
        if not (isinstance(d["image"], str) and d["image"].endswith(".png")):
            raise bad("'image' must be the path of a PNG picture of the robot")
        image = rel(d["image"])
        if not image.is_file():
            image = None        # a picture is what the robot looks like, never a reason to refuse it: a copy of the file without its picture still runs
    return types.SimpleNamespace(NAME=name, PROFILE=profile, PAYLOAD=commands["payload"], NAVIGATOR_API=commands["navigator_api"], TOOLS=tools,
                                 SIM=rel(sim) if sim else None, PLACEMENTS=placements, REGISTRATION=path,
                                 STATUS=status, ENVIRONMENTS=environments, IMAGE=image, CALLED=d.get("called"), DOES=d.get("does"), PARTS=parts)


def _status(d: dict, here: Path, bad) -> tuple:
    """(the robot's status, {environment: its raw entry}) of a registration, each checked by catalogstatus; refused when either is missing."""
    for k in ("status", "environments"):
        if k not in d:
            raise bad(f"'{k}' is required (CAT-5: the robot's status, and a status for each environment it supports)")
    try:
        catalogstatus.check_robot_status(d["status"], "registration")
    except ValueError as exc:
        raise bad(str(exc)) from None
    envs = d["environments"]
    if not (isinstance(envs, dict) and envs):
        raise bad("'environments' must name at least one environment, each {\"status\": \"draft\"} or a verified one")
    for env, raw in envs.items():
        if not ENVIRONMENT_NAME.fullmatch(env):
            raise bad(f"environment name {env!r} must be a simulator's name or real, like mujoco")
        try:
            catalogstatus.check_environment_status(raw, f"environments.{env}")
        except ValueError as exc:
            raise bad(str(exc)) from None
        if "verified" in raw and not (here / raw["verified"]["check"]).is_file():
            raise bad(f"environments.{env}.verified.check is {raw['verified']['check']!r}, which is not beside the registration")
    return d["status"], copy.deepcopy(envs)


def names(inst=False) -> list:
    """The robots registered on this machine: by the installation's registration files, and by entry point."""
    return sorted({ep.name for ep in entry_points(group=GROUP)} | set(_registered(_inst(inst))))


def module(name: str, inst=False):
    """A registered robot: its registration file when the installation names one (it wins over an entry point of the same name),
    else its package's module; LookupError naming the registered ones when there is none by that name."""
    if name == sensors.STAND:
        raise LookupError(STAND_WHY)
    inst = _inst(inst)
    reg = _registered(inst).get(name)
    if reg is not None:
        return load_registration(reg, name)
    found = [ep for ep in entry_points(group=GROUP) if ep.name == name]
    if not found:
        raise LookupError(f"no robot {name!r} registered here (group {GROUP}, or robots.{name}.registration in the installation); "
                          f"registered: {', '.join(names(inst)) or 'none'}")
    return found[0].load()


def profile_source(name: str, inst=False) -> Path:
    """The profile this machine runs the robot on: the installation's `robots.<name>.profile` (a version's file, or the version
    store's folder for the robot: its current version, read again at the start of every run), or when the installation names none
    the robot's own (its registration's `profile`). Always a path, so a runner always hands its navigator `--profile`: the navigator
    reads the file its evaluator reads, never a default of its own that may part from it. LookupError when the robot is not registered.

    A named profile that does not exist, or a store that cannot say its current version, raises ProfileSourceError: no silent
    fallback to the robot's own file, which would run other numbers than the operator chose while the run says nothing wrong.
    `inst`: an Installation, None for none, or False to read this machine's (runfile.installation, not required)."""
    from runfile.profilestore import Store, StoreError
    inst = _inst(inst)
    if name in _pinned:
        return _pinned[name]
    r = inst.robot(name) if inst is not None else None
    if r is None or r.profile is None:
        return Path(module(name, inst).PROFILE)
    p = r.profile
    where = f"{inst.source}: robots.{name}.profile"
    if p.is_dir():
        try:
            n = Store(p.parent).current(p.name)
        except StoreError as e:
            raise ProfileSourceError(f"{where} is the version store {p}, which cannot say its current version ({e}): refused") from None
        if n is None:
            raise ProfileSourceError(f"{where} is the version store {p}, which has no version yet: refused (seed it first)")
        return p
    if not p.is_file():
        raise ProfileSourceError(f"{where} is {p}, which does not exist: refused (no fallback to the robot's own profile)")
    return p


_pinned: dict = {}      # robot -> the stored version's file this process runs it on (pin_profile_version)


def profile_version_file(name: str, n: int, inst=False) -> Path:
    """The stored version N of the robot's profile on this machine, `<state>/profiles/<robot>/N.json`, read through the version's own number and never through `current`
    (RFC-0044 section 4.4). ProfileSourceError when the installation names no state folder, or the store has no such version, or the file is not a valid profile."""
    from runfile import installation, layout, profile
    from runfile.profilestore import Store, StoreError
    inst = _inst(inst)
    try:
        folder = layout.profiles(inst)
    except installation.NotNamed:
        raise ProfileSourceError("a stored profile version needs the installation's `state` (or `data`, whose state/ folder is the default), where the profile versions are kept") from None
    try:
        p = Store(folder).path(name, n)
    except StoreError as e:
        raise ProfileSourceError(str(e)) from None
    if not p.is_file():
        raise ProfileSourceError(f"{name} has no stored profile version {n} ({p}): refused (no fallback to the robot's own profile)")
    try:
        profile.validate_profile(json.loads(p.read_text()))
    except (OSError, ValueError, profile.FormatError) as e:
        raise ProfileSourceError(f"{p}: not a valid profile ({e}): refused") from None
    return p


def pin_profile_version(name: str, n: int, inst=False) -> Path:
    """This process runs the robot on stored version N from now on: `profile_source` and `profile_file` give that version's file, whatever the installation names and whatever
    the store's `current` is (a candidate is evaluated with `current` left alone). The one place a runner process takes a version; nothing else reads a version of its own."""
    p = profile_version_file(name, n, inst)
    _pinned[name] = p
    return p


def variant(name: str, default: str, inst=False) -> str:
    """The profile variant this machine runs the robot in, from the one place it is named: the installation's
    `robots.<name>.variant`, else `default` (the reader knows its own: the runner, whether its host has a truth; Mission
    Control, its adapter)."""
    inst = _inst(inst)
    r = inst.robot(name) if inst is not None else None
    return r.variant if r is not None and r.variant is not None else default


def profile_file(name: str, inst=False) -> Path:
    """The one profile file the robot runs now: the installation's (a store folder's current version), else the robot's own."""
    from runfile.profilestore import resolve
    inst = _inst(inst)
    return resolve(profile_source(name, inst))


def variant_of(environment: str) -> str:
    """The profile variant an environment runs on: `real` for `real`, `sim` for any simulator."""
    return "real" if environment == "real" else "sim"


def states_of(reg, profile_path) -> dict:
    """{environment: {status, state, verified?}} of a registered robot: `state` is draft, verified or stale (catalogstatus.environment_state) against the merged
    profile of `profile_path` in the environment's variant. A draft needs no profile read."""
    from runfile import profile
    merged: dict = {}
    out = {}
    for env, raw in getattr(reg, "ENVIRONMENTS", {}).items():
        if raw["status"] == "verified" and variant_of(env) not in merged:
            merged[variant_of(env)] = profile.load_profile(profile_path, variant_of(env)).data
        row = {"status": raw["status"], "state": catalogstatus.environment_state(raw, merged.get(variant_of(env), {}))}
        if "verified" in raw:
            row["verified"] = copy.deepcopy(raw["verified"])
        out[env] = row
    return out


def environment_states(name: str, inst=False) -> dict:
    """Each environment of a registered robot read now (`states_of`), against the profile this machine runs the robot on (`profile_file`). {} for a robot that is
    registered by entry point, with no registration file."""
    inst = _inst(inst)
    return states_of(module(name, inst), profile_file(name, inst))


def robot_status(name: str, inst=False) -> str | None:
    """`active` or `retired`; None for a robot with no registration file."""
    return getattr(module(name, _inst(inst)), "STATUS", None)


def main(argv=None) -> int:
    """`python -m runfile.registry states <registration.json>...`: one line per environment, `<robot> <environment> <draft|verified|stale>`, from the file's own
    profile; the nightly's report. Exit 1 when a file is refused."""
    args = list(sys.argv[1:] if argv is None else argv)
    if len(args) < 2 or args[0] != "states":
        print("usage: python -m runfile.registry states <registration.json>...", file=sys.stderr)
        return 2
    code = 0
    for f in map(Path, args[1:]):
        try:
            reg = load_registration(f, f.parent.name)
            for env, row in states_of(reg, reg.PROFILE).items():
                print(f"{reg.NAME} {env} {row['state']}")
        except (RegistrationError, ValueError, OSError) as exc:
            print(f"{f.parent.name} refused {exc}")
            code = 1
    return code


if __name__ == "__main__":
    sys.exit(main())
