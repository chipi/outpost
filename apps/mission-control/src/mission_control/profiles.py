"""A robot's profile versions through Mission Control (phase 5 step 1, RFC-0023 D10): Mission Control is the one writer of this
machine's version store (runfile.profilestore, under the installation's `state` folder); the runner and the navigator only read it.
A change is saved as the next version and runs from the next goal; going back makes an older version current again; a version is
carried to another machine as an export and imported there (its checksum checked); two versions are compared leaf by leaf.

Only a robot whose robot file points at its profile (`robot`, robots.py) has versions here. Writing needs the installation to run
what is written: its `state` folder, and `robots.<robot>.profile` naming that store's folder for the robot. A save that would not
run (the installation names another file, or none) is refused saying what to change, never written to be ignored."""

from __future__ import annotations

import hashlib
import json
import threading
from pathlib import Path

from runfile import installation, layout, modelrecord, registry
from runfile.profile import FormatError, Profile, checksum, merge_variant, validate_profile
from runfile.profilestore import Store, StoreError, diff, version_of

from . import promotions
from .errors import ApiError, conflict, invalid
from .robots import ConfigError, RobotConfig, profile_of


def _robot(rt):
    if rt.cfg.robot is None:
        raise ApiError(404, "no_profile", f"{rt.cfg.id}'s robot file holds the robot itself: it has no profile versions "
                       f"(a robot file with \"robot\" points at a profile)")
    return rt.cfg.robot


def _where():
    try:
        inst = installation.load(required=False)
    except installation.InstallationError as exc:
        raise conflict("installation", str(exc)) from None
    return inst


def _store(robot: str):
    """The store and why it may not be written (None when it may)."""
    inst = _where()
    try:
        folder = layout.profiles(inst)
    except installation.NotNamed:
        where = inst.source if inst is not None else installation.where()
        return None, (f'no state folder: add "state" to {where}, for example "state": "~/.local/state/outpost" '
                      f"(the versions are kept in its profiles/ folder)")
    store = Store(folder)
    folder = store.folder(robot)
    named = inst.robot(robot).profile if inst.robot(robot) is not None else None
    if named is None:
        return store, (f'robots.{robot}.profile is not set in {inst.source}: add it, for example '
                       f'"robots": {{"{robot}": {{"profile": "{folder}"}}}}')
    if named.resolve() != folder.resolve():
        return store, (f"robots.{robot}.profile in {inst.source} is {named}, not the store's folder {folder}: a saved "
                       f"version would not run; set it to {folder}")
    return store, None


def _writable(robot: str) -> Store:
    store, why = _store(robot)
    if why:
        raise conflict("profile_not_writable", why)
    return store


def _call(fn, *a):
    try:
        return fn(*a)
    except StoreError as exc:
        raise invalid(str(exc), code="profile") from None


def _fits(rt, raw) -> None:
    """A version is checked as Mission Control's robot before it is written: a valid profile Mission Control could not load (a
    guardrail its capabilities do not list, a state rate above the robot's limit) is refused, nothing written."""
    try:
        validate_profile(raw)
    except FormatError as exc:
        raise invalid(f"not a valid profile: {exc}", code="profile") from None
    try:
        RobotConfig(rt.cfg.file, profile=profile_of(raw, rt.cfg.variant, {"checksum": checksum(raw), "version": None}), environments=rt.cfg.environments)
    except ConfigError as exc:
        raise invalid(f"not a robot Mission Control can run: {exc}", code="profile") from None


_switching = threading.RLock()       # one change of the current version at a time: a promotion reads what is current and then changes it


def _reload(rt) -> None:
    """Mission Control's view of the robot follows the version it made current; the poses' scale follows at the next goal (the
    navigator reads the version at a goal's start)."""
    with rt.mutex:
        rt.cfg.reload()


def view(rt) -> dict:
    """The robot's profile here: which file runs now (its checksum and version), the store's versions, and whether it is written."""
    robot = _robot(rt)
    store, why = _store(robot)
    try:
        running = registry.profile_file(robot)
        raw = json.loads(running.read_text())
    except (LookupError, registry.ProfileSourceError, StoreError, OSError, ValueError) as exc:
        raise conflict("profile", f"robot {robot!r}: {exc}") from None
    versions, current = [], None
    if store is not None:
        current = _call(store.current, robot)
        versions = [{"version": n, "checksum": checksum(_call(store.read, robot, n)), "current": n == current}
                    for n in store.versions(robot)]
    return {"robot": robot, "variant": rt.cfg.variant, "running": {"path": str(running), "checksum": checksum(raw)},
            "current": current, "versions": versions, "writable": why is None, "why_not": why, "profile": raw}


def start_from(rt) -> tuple:
    """(the profile a change starts from, whole, and its version or None): what a goal would run now; with the installation's store still
    empty, the robot's own file, which the first save seeds it with."""
    robot = _robot(rt)
    try:
        path = registry.profile_file(robot)
    except (StoreError, registry.ProfileSourceError):        # the store folder not made yet, or made and empty: a save seeds it
        path = Path(registry.module(robot).PROFILE)
    return json.loads(path.read_text()), version_of(path)


def _model_now(store, robot):
    """The sha256 of the learned controller the robot runs in the simulator now (its current version's), None for the rules or a store with no version."""
    cur = _call(store.current, robot)
    return promotions.sim_model(_call(store.read, robot, cur)) if cur is not None else None


def _switch(rt, store, robot, led, client, raw, make):
    """`make()` makes a version current, and its result is returned. A version naming a learned controller other than the one on the robot is refused first, nothing
    written: a model reaches a robot by a promotion only (RFC-0059 section 5; PRD-005 FR6.3). A version that names the rules while a promoted model is on the robot takes it
    off, and that is recorded as a going back, so the record says what is on the robot; if the row cannot be written the earlier version is current again. `raw` is None for
    an import that is not valid, which `make` refuses. `led` None records nothing (the calibration, which never changes the controller)."""
    with _switching:
        named, now = promotions.sim_model(raw) if raw is not None else None, _model_now(store, robot)
        if named is not None and named != now:
            raise conflict("promotion_required", f"that version puts the learned controller {named[:8]}... on {rt.cfg.id}, which runs {'the rules' if now is None else now[:8] + '...'}: "
                           f"a trained model reaches a robot by the operator's promotion (POST /robots/{rt.cfg.id}/promotions), never by saving or choosing a version")
        before = _call(store.current, robot)
        on = led.on(robot, now, before) if led is not None else None
        out = make()
        if on is not None and named is None:
            n = _call(store.current, robot)
            try:
                led.record(robot, "back", n, before, None, client, f"version {n} made current in place of version {before}, which has the model {now[:8]}...")
            except BaseException:
                _call(store.use, robot, before)
                _reload(rt)
                raise
        _reload(rt)
        return out


def save(rt, raw, led=None, client=None) -> dict:
    """A changed profile as the next version, made current (the store seeded from the robot's own file first, if empty)."""
    robot = _robot(rt)
    if not isinstance(raw, dict):
        raise invalid("profile: the whole profile, a JSON object")
    store = _writable(robot)
    _fits(rt, raw)

    def make():
        if store.current(robot) is None:
            _call(store.seed, robot, registry.module(robot).PROFILE)
        return _call(store.save, robot, raw)
    n = _switch(rt, store, robot, led, client, raw, make)
    return {"robot": robot, "version": n, "checksum": checksum(raw), "applies": "from the next goal"}


def use(rt, n, led=None, client=None) -> dict:
    robot = _robot(rt)
    if isinstance(n, bool) or not isinstance(n, int):
        raise invalid("version: a version's number")
    store = _writable(robot)
    raw = _call(store.read, robot, n)
    _fits(rt, raw)
    _switch(rt, store, robot, led, client, raw, lambda: _call(store.use, robot, n))
    return {"robot": robot, "current": n, "applies": "from the next goal"}


def export(rt, n=None) -> dict:
    robot = _robot(rt)
    store, _ = _store(robot)
    if store is None:
        raise conflict("no_store", "this machine has no version store (no installation state folder)")
    return _call(store.export, robot, n)


def import_(rt, exported, led=None, client=None) -> dict:
    robot = _robot(rt)
    store = _writable(robot)
    raw = exported["profile"] if isinstance(exported, dict) and isinstance(exported.get("profile"), dict) else None
    if raw is not None:
        _fits(rt, raw)

    def make():
        if store.current(robot) is None:
            _call(store.seed, robot, registry.module(robot).PROFILE)
        return _call(store.import_, robot, exported)
    n = _switch(rt, store, robot, led, client, raw, make)
    return {"robot": robot, "version": n, "current": store.current(robot)}


def compare(rt, a: int, b: int, notes: bool = False) -> dict:
    robot = _robot(rt)
    store, _ = _store(robot)
    if store is None:
        raise conflict("no_store", "this machine has no version store (no installation state folder)")
    ra, rb = _call(store.read, robot, a), _call(store.read, robot, b)
    rows = diff(ra, rb, notes)
    values, all_rows = diff(ra, rb, False), diff(ra, rb, True)
    # two versions that differ only in their notes (measured, why) have two checksums: said, so an empty list does not read "same"
    return {"robot": robot, "a": a, "b": b, "changes": [{"path": p, "a": x, "b": y} for p, x, y in rows],
            "notes_changed": len(all_rows) - len(values), "only_notes": not values and len(all_rows) > 0}


# --- a trained model on a simulated robot, and going back (RFC-0059 step P4; PRD-005 FR6) ------------------------------------------

def _model_agrees(rt, robot: str, raw: dict, sha: str) -> None:
    """The model the version names is the file it says, for this robot and layer, and the robot's profile is what the model's record says it trained on (FR6.2). The record
    carries no walker: what it says of the body is its robot, layer, observation layout and `trained_on` values, which is all that is compared."""
    try:
        folder = layout.models(_where())
    except installation.NotNamed as exc:
        raise conflict("models_not_named", str(exc)) from None
    path, side = modelrecord.model_path(folder, sha), modelrecord.record_path(folder, sha)
    if not path.is_file():
        raise conflict("model_missing", f"the model {sha[:12]}... is not in the models folder {folder}: import it first, `outpost-runner model import`")
    if hashlib.sha256(path.read_bytes()).hexdigest() != sha:
        raise conflict("model_checksum", f"{path}: the file's checksum is not its name: refused")
    try:
        rec = modelrecord.read(side)
    except ValueError as exc:
        raise conflict("model_record", str(exc)) from None
    if rec is None:
        raise conflict("model_record", f"{side} is a bare sidecar, not a model record: import the model")
    if rec["sha256"] != sha or rec["robot"] != robot or rec["layer"] != promotions.LAYER:
        raise conflict("model_mismatch", f"the model's record is for {rec['robot']}'s {rec['layer']} (sha256 {rec['sha256'][:12]}...), not {robot}'s {promotions.LAYER} {sha[:12]}...")
    if rec["obs_layout"] != modelrecord.OBS_LAYOUT:
        raise conflict("model_mismatch", f"the model's observation layout is {rec['obs_layout']!r}, the robot's controller builds {modelrecord.OBS_LAYOUT!r}")
    said = modelrecord.trained_on_report(rec, Profile(merge_variant(raw, "sim"), "sim"))
    if said:
        raise conflict("model_mismatch", "the robot's profile is not what the model trained on: " + "; ".join(said))


def promote(rt, led, client: str, body: dict) -> dict:
    """The operator puts a trained model on a simulated robot: `body.version`, a saved version that names it, is made current and the promotion recorded with the comparison shown.
    Everything is checked before anything changes; if the row cannot be written the earlier version is current again."""
    robot = _robot(rt)
    if rt.cfg.variant != "sim":
        raise conflict("not_simulated", f"{rt.cfg.id} runs in {rt.cfg.variant!r}: a trained model is put on a simulated robot only, until the real-robot safety review (ADR-0028 decision 6)")
    n = body.get("version")
    if isinstance(n, bool) or not isinstance(n, int):
        raise invalid("version: a version's number")
    reason, (project, attempt), comparison = promotions.reason_of(body), promotions.project_of(body), promotions.comparison_of(body.get("comparison"))
    store = _writable(robot)
    raw = _call(store.read, robot, n)
    _fits(rt, raw)
    sha = promotions.sim_model(raw)
    if sha is None:
        raise conflict("no_model", f"version {n} names the rules as its local controller: there is no model to put on the robot")
    _model_agrees(rt, robot, raw, sha)
    with _switching:
        before = _call(store.current, robot)
        if before is None or before == n:
            raise conflict("no_way_back" if before is None else "already_current",
                           "the store has no current version to go back to" if before is None else f"version {n} is current already: there is nothing to go back to from it")
        _call(store.use, robot, n)
        try:
            row = led.record(robot, "promote", n, before, sha, client, reason, project, attempt, comparison)
        except BaseException:
            _call(store.use, robot, before)
            _reload(rt)
            raise
        _reload(rt)
    return row


def back(rt, led, client: str, body: dict) -> dict:
    """Makes current the version that was current before the model now on the robot was put there, and records it. Safe to ask of anyone: it takes a model off."""
    robot = _robot(rt)
    reason = promotions.reason_of(body)
    store = _writable(robot)
    with _switching:
        before = _call(store.current, robot)
        on = led.on(robot, _model_now(store, robot), before)
        if on is None:
            raise conflict("nothing_promoted", f"no promoted model is on {rt.cfg.id}: there is nothing to go back from")
        raw = _call(store.read, robot, on["from_version"])
        _fits(rt, raw)
        _call(store.use, robot, on["from_version"])
        try:
            row = led.record(robot, "back", on["from_version"], before, promotions.sim_model(raw), client, reason)
        except BaseException:
            _call(store.use, robot, before)
            _reload(rt)
            raise
        _reload(rt)
    return row


def promotion_list(rt, led) -> dict:
    """The robot's promotions, newest first; `on`: the one whose model is on the robot now, else None; `models`: the stored versions that name a trained model, newest first, which are
    what a promotion can choose from."""
    robot = _robot(rt)
    store, _ = _store(robot)
    models = []
    for n in sorted(store.versions(robot), reverse=True) if store is not None else []:
        try:
            sha = promotions.sim_model(store.read(robot, n))
        except StoreError:
            continue        # a version that does not read is the Settings tab's to say; it cannot be promoted either
        if sha is not None:
            models.append({"version": n, "model_sha256": sha})
    return {"robot": robot, "current": _call(store.current, robot) if store is not None else None, "models": models, "promotions": led.list(robot), "on": led.on(robot, _model_now(store, robot), _call(store.current, robot)) if store is not None else None}
