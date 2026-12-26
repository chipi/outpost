"""Where the lab keeps its files (ADR-0043): one function per folder, each asked of the installation. One root, the installation's `data`; every
other folder has a fixed name under it unless the installation names that folder itself. A key the installation names always wins over the default.

    <data>/runs/  scenes/  evaluations/  models/       the records and artifacts (the unit to back up) ...
    <data>/datasets/  training/                        ... and so are these two, which nothing else holds: the Label datasets (frames and a person's
                                                        decisions) and each import's bundle and receipt. A `models` the installation names
                                                        elsewhere is backed up where it is
    <data>/state/workshop/calls/                       ... and this, the Workshop's calls file: the only list of the real frames sent to a cloud
                                                        model. The rest of state/ is the programs' own state; the Mission Control store holds
                                                        the training ledger (back it up before a migration)
    <data>/index/index.sqlite                          the Observatory's index (a local disk: sqlite with WAL)
    <data>/state/observatory/  control/  deploy/       the state of this checkout's programs: videos and backups, Mission Control's store,
    <data>/state/workshop/                             the deployed stack's trees and copies, the Workshop's units file and presets (the installation's
                                                        `units` moves the file); a sensor recording is a run, under <data>/runs
    <data>/nightly/                                    the nightly's output (its scratch is not here)
    <state>/profiles/  <state>/host/<robot>-<env>/     the profile store and the host service's files; <state> is the installation's `state`,
                                                        else <data>/state (the host service's Unix sockets live here: keep the path short)
    <data>/datasets/<name>/                            the Workshop's Label datasets (RFC-0056)
    <data>/training/<job id>/                          what each imported training result brought (RFC-0057); always here, no installation key moves it

The keys that stay separate are `data`, `state`, `models` and `index`. Scratch (OUTPOST_SCRATCH, TMPDIR, TEST_TMP), the simulator lock and the
Pollen and link caches are not here and never default into `data`. The environment's overrides (OBSERVATORY_DATA, OBSERVATORY_INDEX, ...) stay with
the programs that read them; this module reads the installation only. Standard library only."""

from __future__ import annotations

from pathlib import Path

from runfile import installation
from runfile.installation import NotNamed

INDEX_FILE = "index.sqlite"
GUIDE = "docs/guides/migrate-the-layout.md"


class Unmigrated(NotNamed):
    """A default folder that is not there, beside the old default of before the layout that is: the program would start empty and look as if the files were lost."""


def _fresh(inst, new: Path, old_rel: str) -> Path:
    """`new`, the default; refused when the old default (origin/main's: beside the data folder, <parent of data>/<old_rel>) exists and `new` does not."""
    old = data(inst).parent / old_rel
    if old.exists() and not new.exists():
        raise Unmigrated(f"{new} is the default and is not there, but {old} is: migrate first ({GUIDE}), or name the folder you mean")
    return new


def _need_data(inst, what: str) -> Path:
    if inst is None or inst.data is None:
        where = inst.source if inst is not None else installation.where()
        raise NotNamed(f"no {what}: name `data` in {where} (the installation file), the root the lab's folders sit under")
    return inst.data


def data(inst) -> Path:
    return _need_data(inst, "data folder")


def runs(inst) -> Path:
    return data(inst) / "runs"


def scenes(inst) -> Path:
    return data(inst) / "scenes"


def evaluations(inst) -> Path:
    return data(inst) / "evaluations"


def models(inst) -> Path:
    """The installation's `models`, else <data>/models."""
    return inst.models if inst is not None and inst.models is not None else _need_data(inst, "models folder") / "models"


def training(inst) -> Path:
    """<data>/training: one folder per imported result, named by its job id (RFC-0057). No installation key moves it, so the importer and the Observatory read one place."""
    return _need_data(inst, "training folder") / "training"


def datasets(inst) -> Path:
    """<data>/datasets: the Workshop's Label datasets, one folder per name (RFC-0056)."""
    return _need_data(inst, "datasets folder") / "datasets"


def index(inst) -> Path:
    """The installation's `index` (the file), else <data>/index/index.sqlite."""
    if inst is not None and inst.index is not None:
        return inst.index
    return _fresh(inst, _need_data(inst, "index") / "index" / INDEX_FILE, f"state/miniview/{INDEX_FILE}")


def index_dir(inst) -> Path:
    """The folder of the index, the one folder the deployed Observatory mounts."""
    return index(inst).parent


def lab_state(inst) -> Path:
    """<data>/state: the state of this checkout's programs. It does not follow the installation's `state`, which is the host service's."""
    return _need_data(inst, "state folder") / "state"


def state(inst) -> Path:
    """The installation's `state`, else <data>/state."""
    return inst.state if inst is not None and inst.state is not None else lab_state(inst)


def observatory(inst) -> Path:
    """The Observatory's own files: the render service's videos, the backups."""
    return _fresh(inst, lab_state(inst) / "observatory", "state/miniview")


def control(inst) -> Path:
    return _fresh(inst, lab_state(inst) / "control", "state/control")


def deploy(inst) -> Path:
    return _fresh(inst, lab_state(inst) / "deploy", "state/deploy")


def nightly(inst) -> Path:
    return _fresh(inst, data(inst) / "nightly", "nightly")


def workshop(inst) -> Path:
    """The Workshop's own files: the units file (unless the installation's `units` names it) and the presets."""
    return lab_state(inst) / "workshop"


def units(inst) -> Path:
    """The installation's `units`, else <data>/state/workshop/units.json."""
    return inst.units if inst is not None and inst.units is not None else workshop(inst) / "units.json"


def profiles(inst) -> Path:
    return state(inst) / "profiles"


def host(inst) -> Path:
    return state(inst) / "host"


FOLDERS = ("data", "runs", "scenes", "evaluations", "models", "index", "index_dir", "lab_state", "state", "observatory", "control", "deploy",
           "nightly", "profiles", "host", "workshop", "units", "training", "datasets")


def resolve(inst) -> dict:
    """Every folder, by name: what the tests and scripts/folders.py print."""
    return {name: globals()[name](inst) for name in FOLDERS}
