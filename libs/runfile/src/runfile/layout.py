"""Where the lab keeps its files (ADR-0043): one function per folder, each asked of the installation. One root, the installation's `data`; every
other folder has a fixed name under it unless the installation names that folder itself. A key the installation names always wins over the default.

    <data>/runs/  scenes/  evaluations/  models/       the records and artifacts (the unit to back up)
    <data>/index/index.sqlite                          the Observatory's index (a local disk: sqlite with WAL)
    <data>/state/observatory/  control/  deploy/  nightly/   the state of this checkout's programs: videos and backups, Mission Control's store,
                                                        the deployed stack's trees and copies, the nightly's output
    <state>/profiles/  <state>/host/<robot>-<env>/     the profile store and the host service's files; <state> is the installation's `state`,
                                                        else <data>/state (the host service's Unix sockets live here: keep the path short)

The keys that stay separate are `data`, `state`, `models` and `index`. Scratch (OUTPOST_SCRATCH, TMPDIR, TEST_TMP), the simulator lock and the
Pollen and link caches are not here and never default into `data`. The environment's overrides (OBSERVATORY_DATA, OBSERVATORY_INDEX, ...) stay with
the programs that read them; this module reads the installation only. Standard library only."""

from __future__ import annotations

from pathlib import Path

from runfile import installation
from runfile.installation import NotNamed

INDEX_FILE = "index.sqlite"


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


def index(inst) -> Path:
    """The installation's `index` (the file), else <data>/index/index.sqlite."""
    return inst.index if inst is not None and inst.index is not None else _need_data(inst, "index") / "index" / INDEX_FILE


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
    return lab_state(inst) / "observatory"


def control(inst) -> Path:
    return lab_state(inst) / "control"


def deploy(inst) -> Path:
    return lab_state(inst) / "deploy"


def nightly(inst) -> Path:
    return lab_state(inst) / "nightly"


def profiles(inst) -> Path:
    return state(inst) / "profiles"


def host(inst) -> Path:
    return state(inst) / "host"


FOLDERS = ("data", "runs", "scenes", "evaluations", "models", "index", "index_dir", "lab_state", "state", "observatory", "control", "deploy",
           "nightly", "profiles", "host")


def resolve(inst) -> dict:
    """Every folder, by name: what the tests and scripts/lab_paths.py print."""
    return {name: globals()[name](inst) for name in FOLDERS}
