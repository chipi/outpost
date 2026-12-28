"""The worlds people made, each with every version of it (RFC-0063 section 14). A folder a world: `<root>/<id>/events.jsonl`, one JSON line an event, appended and never rewritten, and
`<root>/<id>/<n>.json`, the world file of version n as it was built then: a later builder changes no world that is there.

A version is the steps and the words that led to it. Going back makes a new version with the old steps, so nothing is lost and a run's world can always be found. Nothing is deleted: a world is
put away. A change names the version it was made on; when another came in between it is refused (`Stale`), so two people never undo each other in silence."""

import fcntl
import hashlib
import json
import os
import re
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path

from runfile import scenefile

from . import build

ID = re.compile(r"[a-z0-9]+(?:-[a-z0-9]+)*")
MAX_WORLDS, MAX_VERSIONS, MAX_STEPS, MAX_NAME, MAX_SAID = 500, 500, 500, 60, 4000


class WorldError(ValueError):
    """`code`: not_found, stale, bad_request, too_many or broken."""

    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code = code


def _text(v, what: str, most: int, needed: bool = True) -> str:
    if v is None and not needed:
        return ""
    if not isinstance(v, str) or (needed and not v.strip()) or len(v) > most or any(ord(c) < 32 and c not in "\n\t" for c in v):
        raise WorldError("bad_request", f"{what} is a text of at most {most} characters")
    return v.strip()


def site_of(world: str, description: dict) -> str:
    """The key of the places a person saves in this world. A world is written around its robot's start (`build`), so another start is another frame, and what was saved in the old one would lie
    in the wrong place: it gets places of its own. Any other change keeps them."""
    site = description["steps"][0]
    where = json.dumps([site.get("start"), site.get("from"), None if site.get("start") else site["size"]])
    return f"{world}-{hashlib.sha256(where.encode()).hexdigest()[:6]}"


class WorldStore:
    def __init__(self, root: Path, clock=None):
        self.root, self._clock = Path(root), clock or (lambda: datetime.now(timezone.utc))

    # ---- reading ----
    def _events(self, wid: str) -> list:
        path = self._file(wid)
        out = []
        raw = path.read_bytes()
        whole, _, torn = raw.rpartition(b"\n")      # a last line with no end is a write that was never answered
        for i, line in enumerate(whole.split(b"\n") if whole else [], 1):
            try:
                e = json.loads(line)
                ok = isinstance(e, dict) and e["n"] == i and e["kind"] in ("version", "name", "away")
            except (ValueError, KeyError):
                ok = False
            if not ok:
                raise WorldError("broken", f"the history of the world {wid!r} cannot be read at line {i}: nothing is repaired, and nothing more is written to it")
            out.append(e)
        if not out:
            raise WorldError("not_found", f"there is no world {wid!r}")
        return out

    def _file(self, wid: str) -> Path:
        if not isinstance(wid, str) or not ID.fullmatch(wid) or len(wid) > 80 or not (self.root / wid / "events.jsonl").is_file():
            raise WorldError("not_found", f"there is no world {wid!r}")
        return self.root / wid / "events.jsonl"

    def read(self, wid: str) -> dict:
        """`{id, name, away, made, changed, version, versions: [{version, time, client, said, steps_asked?, back_to?, scene}], description}`: the newest version's description."""
        events = self._events(wid)
        versions = [e for e in events if e["kind"] == "version"]
        out = {"id": wid, "name": versions[-1]["description"]["name"], "away": False, "made": events[0]["time"], "changed": events[-1]["time"], "version": len(versions),
               "from": versions[0].get("from"), "description": versions[-1]["description"],
               "versions": [{"version": i, **{k: e[k] for k in ("time", "client", "said", "asked", "back_to", "scene") if k in e}} for i, e in enumerate(versions, 1)]}
        for e in events:
            if e["kind"] == "name":
                out["name"] = e["name"]
            elif e["kind"] == "away":
                out["away"] = e["away"]
        return out

    def list(self) -> dict:
        """`{worlds: [...], problems: [...]}`, newest first, without their versions and steps; a world whose history cannot be read is a problem beside the others, not an end to the list."""
        worlds, problems = [], []
        for p in sorted(self.root.glob("*/events.jsonl")) if self.root.is_dir() else []:
            try:
                w = self.read(p.parent.name)
                worlds.append({**{k: v for k, v in w.items() if k not in ("versions", "description")}, "scene": w["versions"][-1]["scene"], "site": self.scene(w["id"])["made"]["site"]})
            except (WorldError, OSError) as exc:
                problems.append(str(exc))
        return {"worlds": sorted(worlds, key=lambda w: w["changed"], reverse=True), "problems": problems}

    def description(self, wid: str, version: int | None = None) -> dict:
        return self._version(wid, version)[1]["description"]

    def _version(self, wid: str, version: int | None) -> tuple:
        versions = [e for e in self._events(wid) if e["kind"] == "version"]
        n = len(versions) if version is None else version
        if isinstance(n, bool) or not isinstance(n, int) or not 1 <= n <= len(versions):
            raise WorldError("not_found", f"the world {wid!r} has the versions 1 to {len(versions)}, and not {version!r}")
        return n, versions[n - 1]

    def scene(self, wid: str, version: int | None = None) -> dict:
        """The world file of a version, as it was built then; its id says what is in it, and it is checked."""
        n, e = self._version(wid, version)
        scene = json.loads((self.root / wid / f"{n}.json").read_text())
        if scene.get("id") != e["scene"] or scenefile.content_id(scene) != e["scene"]:
            raise WorldError("broken", f"version {n} of {wid!r} is not the world that was saved: its file was changed")
        return scene

    def by_scene(self, scene: str) -> dict:
        """The version whose world file has this id, as a program that brings a robot up in it needs it: `{world, version, newest, name, site, scene, rooms_before}`; `rooms_before` are the rooms
        other versions had and this one has not."""
        for p in sorted(self.root.glob("*/events.jsonl")) if self.root.is_dir() else []:
            try:
                w = self.read(p.parent.name)
                n = next((v["version"] for v in reversed(w["versions"]) if v["scene"] == scene), None)
                if n is None:
                    continue
                file = self.scene(w["id"], n)
                rooms = {r["name"] for r in file["rooms"]}
                before = {r["name"] for v in w["versions"] if v["version"] != n for r in json.loads((self.root / w["id"] / f"{v['version']}.json").read_text())["rooms"]}
                return {"world": w["id"], "version": n, "newest": w["version"], "name": w["name"], "site": file["made"]["site"], "scene": file, "rooms_before": sorted(before - rooms)}
            except WorldError as exc:
                if exc.code == "broken" and scene in p.read_text(errors="replace"):
                    raise
        raise WorldError("not_found", f"no world made here has the file {scene!r}")

    # ---- writing ----
    @contextmanager
    def _lock(self):
        self.root.mkdir(parents=True, exist_ok=True)
        with open(self.root / ".lock", "a") as f:
            fcntl.flock(f, fcntl.LOCK_EX)
            yield

    def _append(self, wid: str, event: dict, count: int) -> None:
        path = self.root / wid / "events.jsonl"
        line = json.dumps({"n": count + 1, "time": self._clock().strftime("%Y-%m-%dT%H:%M:%SZ"), **event}, ensure_ascii=False, separators=(",", ":")).encode() + b"\n"
        with open(path, "ab") as f:
            size = f.tell()
            if size:
                with open(path, "rb") as r:
                    end = r.read().rfind(b"\n") + 1
                if end != size:
                    f.truncate(end)
            f.write(line)
            f.flush()
            os.fsync(f.fileno())

    def _keep(self, wid: str, event: dict, count: int, version: int) -> None:
        """The version's file first, then its line: a line never names a file that is not there."""
        d = event["description"]
        if len(d["steps"]) > MAX_STEPS or version > MAX_VERSIONS:
            raise WorldError("too_many", f"a world has at most {MAX_STEPS} steps and {MAX_VERSIONS} versions")
        scene = {**build.build(d), "made": {"world": wid, "version": version, "site": site_of(wid, d)}}
        scene["id"] = scenefile.content_id(scene)
        (self.root / wid).mkdir(exist_ok=True)
        part = self.root / wid / f"{version}.part"
        part.write_text(build.canonical(scene))
        os.replace(part, self.root / wid / f"{version}.json")
        self._append(wid, {"kind": "version", **event, "scene": scene["id"]}, count)

    def create(self, description: dict, said: str = "", client: str = "", origin: dict | None = None) -> dict:
        """A new world, version 1. `origin`: `{world, version}` it was copied from."""
        if not isinstance(description, dict) or set(description) - {"world", "name", "steps", "kind"}:
            raise WorldError("bad_request", "a world is {world: 1, name, steps}")       # a kind is not kept: what is made here is never a challenge's scene
        d = {"world": description.get("world"), "name": _text(description.get("name"), "a world's name", MAX_NAME), "steps": description.get("steps")}
        build.build(d)                                      # refused here, before there is a folder
        d["steps"] = build.named(d["steps"])
        with self._lock():
            if sum(1 for _ in self.root.glob("*/events.jsonl")) >= MAX_WORLDS:
                raise WorldError("too_many", f"there are {MAX_WORLDS} worlds")
            base = f"{build.build(d)['id'][:48].strip('-')}-{self._clock():%Y-%m-%d}"
            wid, i = base, 2
            while (self.root / wid).exists():
                wid, i = f"{base}-{i}", i + 1
            self._keep(wid, {"client": _text(client, "client", 40, False), "said": _text(said, "what was asked", MAX_SAID, False), "description": d, **({"from": origin} if origin else {})}, 0, 1)
        return self.read(wid)

    def copy(self, wid: str, version: int | None = None, name: str | None = None, client: str = "") -> dict:
        n, e = self._version(wid, version)
        return self.create({**e["description"], "name": name or f"{self.read(wid)['name'][:MAX_NAME - 5]} copy"}, "", client, {"world": wid, "version": n})

    def _change(self, wid: str, base, make, event: dict) -> dict:
        self._file(wid)
        with self._lock():
            events = self._events(wid)
            versions = [e for e in events if e["kind"] == "version"]
            if base != len(versions) or isinstance(base, bool):
                raise WorldError("stale", f"this change was made on version {base}, and the world is at version {len(versions)} now: look at it first")
            self._keep(wid, {**event, "description": make(versions)}, len(events), len(versions) + 1)
        return self.read(wid)

    def change(self, wid: str, base: int, steps: list, said: str = "", client: str = "") -> dict:
        """The next version: the one at `base` with `steps` applied, all of them or none (`build.apply`: StepError)."""
        return self._change(wid, base, lambda v: build.apply(v[-1]["description"], steps),
                            {"client": _text(client, "client", 40, False), "said": _text(said, "what was asked", MAX_SAID, False), "asked": steps})

    def back(self, wid: str, base: int, to: int, client: str = "") -> dict:
        """The next version: what version `to` was."""
        n, e = self._version(wid, to)
        return self._change(wid, base, lambda v: e["description"], {"client": _text(client, "client", 40, False), "said": "", "back_to": n})

    def rename(self, wid: str, name: str, client: str = "") -> dict:
        name = _text(name, "a world's name", MAX_NAME)
        return self._note(wid, {"kind": "name", "name": name, "client": _text(client, "client", 40, False)})

    def away(self, wid: str, away: bool, client: str = "") -> dict:
        if not isinstance(away, bool):
            raise WorldError("bad_request", "away is true or false")
        return self._note(wid, {"kind": "away", "away": away, "client": _text(client, "client", 40, False)})

    def _note(self, wid: str, event: dict) -> dict:
        self._file(wid)
        with self._lock():
            self._append(wid, event, len(self._events(wid)))
        return self.read(wid)
