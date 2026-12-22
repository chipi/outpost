"""The catalogs the Workshop reads (RFC-0046 amendment A2 and A3): the shared one (this repository's `sensors/`), the private one (one folder per person) and
other people's (a list of folders). Where a file lives decides who sees it, so each model carries the catalog it was read from, and one id in two catalogs is
refused with both named, never silently overridden.

The layout of a private or other catalog is `<folder>/sensors/<id>/sensor.json`, as the repository's. The Workshop only reads them; the one write is
`ensure_default`, which creates the DEFAULT private folder (never a folder that was set: a typo must show, not become a new empty catalog).
`catalog` and `catalogs` are keys of the lab's installation file (`runfile.installation`, RFC-0046 A8, CAT-3; seam.from_installation).
"""
import os
import platform
import shutil
import subprocess
from dataclasses import dataclass
from pathlib import Path

SHARED, PRIVATE = "shared", "private"

DEFAULT_README = """# A private sensor catalog

This folder is a private catalog of the Outpost Workshop: sensor pages kept on this machine, in
`sensors/<id>/sensor.json` (see `sensors/README.md` of the robotics-lab repository for what a page is).

Nothing in it is shared. The Workshop reads it and lists each model here as "private". It can be a
git checkout of a private repository, so the pages are kept somewhere; to share a page, move it into
the shared catalog (the repository's `sensors/`) in a reviewed commit.

To use another folder, set `catalog` in the lab's installation file or start it with `--catalog DIR`.
"""


def _xdg_user_dir() -> str | None:
    """The documents folder `xdg-user-dir DOCUMENTS` names, or None when the tool is not there or says nothing."""
    exe = shutil.which("xdg-user-dir")
    if not exe:
        return None
    try:
        out = subprocess.run([exe, "DOCUMENTS"], capture_output=True, text=True, timeout=5, check=False).stdout.strip()
    except (OSError, subprocess.SubprocessError):
        return None
    return out or None


def default_private_folder(system: str | None = None, env=None, home=None, xdg_user_dir=_xdg_user_dir) -> Path:
    """Where the private catalog is when the installation sets none: a visible folder in the person's documents, as an app's folder in "My Documents".
    macOS `~/Documents/Outpost/catalog`; Linux the XDG documents folder (`xdg-user-dir DOCUMENTS`, else `XDG_DOCUMENTS_DIR`, else `~/Documents`) plus
    `Outpost/catalog`; Windows `%USERPROFILE%\\Documents\\Outpost\\catalog`. The arguments are the platform, the environment and the home, so a test names them."""
    system = system or platform.system()
    env = os.environ if env is None else env
    home = Path(home) if home is not None else Path.home()
    tail = Path("Outpost") / "catalog"
    if system == "Windows":
        return Path(env.get("USERPROFILE") or home) / "Documents" / tail
    if system == "Darwin":
        return home / "Documents" / tail
    # xdg-user-dir answers $HOME when the person has no documents folder: that is "names none", not a place to put a catalog beside their dotfiles
    named = xdg_user_dir()
    if named and Path(named) != home:
        return Path(named) / tail
    return Path(env.get("XDG_DOCUMENTS_DIR") or home / "Documents") / tail


@dataclass(frozen=True)
class Catalog:
    label: str  # "shared", "private" or "other:<folder>"
    folder: Path  # the catalog's folder; its models are in `<folder>/sensors/`, except the shared one, which is given as the sensors folder itself
    sensors: Path
    default: bool = False  # the private folder was not set: the Workshop made the choice, and creates it


class Catalogs:
    def __init__(self, shared_sensors, private=None, others=(), private_default: bool = False):
        shared_sensors = Path(shared_sensors)
        self.catalogs = [Catalog(SHARED, shared_sensors.parent, shared_sensors)]
        if private is not None:
            self.catalogs.append(Catalog(PRIVATE, Path(private), Path(private) / "sensors", private_default))
        for folder in others:
            self.catalogs.append(Catalog(f"other:{folder}", Path(folder), Path(folder) / "sensors"))

    @classmethod
    def build(cls, shared_sensors, setting=None, others=(), override=None, **default_args):
        """`override` is `--catalog`, `setting` the installation's `catalog`; with neither, the default folder."""
        chosen = override if override is not None else setting
        if chosen is not None:
            return cls(shared_sensors, chosen, others)
        return cls(shared_sensors, default_private_folder(**default_args), others, private_default=True)

    def folder_of(self, label: str, sid: str) -> Path | None:
        """The folder of model `sid` in the catalog called `label` (where its page and its pictures are)."""
        c = next((c for c in self.catalogs if c.label == label), None)
        return c.sensors / sid if c else None

    @property
    def private(self) -> Catalog | None:
        return next((c for c in self.catalogs if c.label == PRIVATE), None)

    def ensure_default(self) -> bool:
        """Create the private folder if it is the default and not there yet, with an empty `sensors/` and a README saying what it is; True if it did.
        A folder that was set is never created (as the recordings folder, RFC-0042 section 3.5): `read` reports it."""
        p = self.private
        if p is None or not p.default or p.folder.exists():
            return False
        (p.folder / "sensors").mkdir(parents=True)
        (p.folder / "README.md").write_text(DEFAULT_README)
        return True

    def listing(self, counts: dict | None = None) -> list:
        """What GET /api/v1/catalogs shows: each catalog, its path in use, whether it is the default, and why it cannot be read, if it cannot."""
        out = []
        for c in self.catalogs:
            out.append({"catalog": c.label, "path": str(c.folder), "sensors": str(c.sensors), "default": c.default, "error": self._missing(c),
                        "models": (counts or {}).get(c.label, 0)})
        return out

    @staticmethod
    def _missing(c: Catalog) -> str | None:
        if c.sensors.is_dir():
            return None
        if c.label == SHARED:
            return f"the shared catalog's sensors folder {c.sensors} is not a folder"
        if not c.folder.is_dir():
            how = ("the default private folder is not there (the Workshop creates it when it starts: restart it)" if c.default
                   else "it was set, so the Workshop does not create it: make the folder or correct the setting (`catalog` or `catalogs` in the installation file, or --catalog)")
            return f"the {c.label} catalog's folder {c.folder} does not exist; {how}"
        return f"the {c.label} catalog's folder {c.folder} has no sensors/ folder: a catalog keeps its models in <folder>/sensors/<id>/sensor.json (make it, empty if there are none yet)"

    def read(self, load_pages):
        """({id: page}, [problem], {id: catalog label}): every catalog read with `load_pages(sensors folder)`; a catalog that cannot be read and a page refused are
        problems, each with its catalog. An id in two catalogs is a problem naming both folders and neither page is listed: which one wins is never guessed."""
        found, problems = {}, []
        for c in self.catalogs:
            why = self._missing(c)
            if why:
                problems.append({"folder": str(c.folder), "catalog": c.label, "reason": why})
                continue
            pages, bad = load_pages(c.sensors)
            problems.extend({**b, "catalog": c.label} for b in bad)
            for sid, page in pages.items():
                found.setdefault(sid, []).append((c, page))
        pages, labels = {}, {}
        for sid, entries in found.items():
            if len(entries) == 1:
                pages[sid], labels[sid] = entries[0][1], entries[0][0].label
                continue
            where = " and ".join(f"{c.sensors / sid / 'sensor.json'} ({c.label})" for c, _ in entries)
            problems.append({"folder": sid, "catalog": entries[0][0].label,
                             "reason": f"the sensor id {sid!r} is in two catalogs: {where}; one id is one model, so neither is listed until one is renamed or removed"})
        return pages, problems, labels
