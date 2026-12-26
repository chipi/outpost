"""The lab's folder layout (ADR-0043, runfile/layout.py): one root, the installation's `data`, with fixed names under it; a folder the
installation names itself keeps its path exactly, as the code before the layout resolved it (the rules of origin/main on 2026-12-19, written out
below as `before`); a default only where nothing is named; an unnamed root is an error that says where to name it.
Run: cd libs/runfile && uv run python tests/test_layout.py"""

import atexit
import json
import os
import shutil
import tempfile
from pathlib import Path

from helpers import Checks
from runfile import installation as I
from runfile import layout

check = Checks("LAYOUT")
tmp = Path(tempfile.mkdtemp(prefix="layout-"))
atexit.register(shutil.rmtree, tmp, True)


def load(d: dict, name: str = "installation.json") -> I.Installation:
    p = tmp / name
    p.write_text(json.dumps({"installation": 1, **d}))
    return I.load(p)


def before(inst) -> dict:
    """What each folder was before the layout, from the code of origin/main: runfile.index.default_index (`index`), runfile.catalog.default_data
    and evaluations_folder (`data`, <data>/evaluations), the host service's _state_dir (<state>/host/<entry>), runfile.profilestore's store
    (<state>/profiles), the runner's models_folder (`models`)."""
    return {"data": inst.data, "runs": inst.data / "runs", "scenes": inst.data / "scenes", "evaluations": inst.data / "evaluations",
            "models": inst.models, "index": inst.index, "index_dir": inst.index.parent, "state": inst.state,
            "profiles": inst.state / "profiles", "host": inst.state / "host"}


# the shape of the operator's installation (~/.config/outpost/installation.json), its paths swapped for scratch ones: it names every folder
operator = load({"data": str(tmp / "work/data"), "index": str(tmp / "work/state/miniview/index.sqlite"), "observatory": "http://127.0.0.1:8070",
                 "state": str(tmp / "home/.local/state/outpost"), "models": str(tmp / "work/models"),
                 "robots": {"duck": {"navigator": "127.0.0.1:8061", "gate": str(tmp / "home/.cache/duck-sim/duck-a-gate.sock")}},
                 "environments": [{"robot": "duck", "environment": "pollen", "host": "http://127.0.0.1:8050"}],
                 "simulators": {"pollen": {"microduck": str(tmp / "pollen/microduck")}}})
got, old = layout.resolve(operator), before(operator)
check("an installation that names every folder resolves each exactly as before", all(got[k] == v for k, v in old.items()),
      {k: (got[k], v) for k, v in old.items() if got[k] != v})
check("   the folders it does not name sit under the root: observatory, control, deploy under <data>/state, nightly under <data>",
      [got[k] for k in ("observatory", "control", "deploy", "nightly")] == [operator.data / "state" / n for n in ("observatory", "control", "deploy")] + [operator.data / "nightly"])
check("   the key `state` is the host service's and the profile store's, not the checkout's programs'", got["lab_state"] == operator.data / "state"
      and got["state"] == operator.state != got["lab_state"])

# only the root named: every folder has its default under it
root = load({"data": str(tmp / "lab")}, "root.json")
d = tmp / "lab"
want = {"data": d, "runs": d / "runs", "scenes": d / "scenes", "evaluations": d / "evaluations", "models": d / "models", "index": d / "index/index.sqlite",
        "index_dir": d / "index", "lab_state": d / "state", "state": d / "state", "observatory": d / "state/observatory", "control": d / "state/control",
        "deploy": d / "state/deploy", "nightly": d / "nightly", "profiles": d / "state/profiles", "host": d / "state/host",
        "workshop": d / "state/workshop", "units": d / "state/workshop/units.json", "training": d / "training", "datasets": d / "datasets"}
check("`data` alone: every folder at its fixed name under it", layout.resolve(root) == want, layout.resolve(root))
check("   the index and the Observatory's videos are in separate folders", layout.index_dir(root) != layout.observatory(root)
      and not layout.index(root).is_relative_to(layout.observatory(root)))
try:
    load({"data": str(tmp / "lab"), "training": str(tmp / "t/jobs")}, "tr.json")
    why = "accepted"
except I.InstallationError as e:
    why = str(e)
check("   `training` (RFC-0057) is always <data>/training: an installation key for it is refused", layout.training(root) == d / "training" and "training" in why and why != "accepted", why)
check("   `datasets` (ADR-0043: the Workshop's Label folders) is <data>/datasets, and refused with no data folder", layout.datasets(root) == d / "datasets" and "datasets" in layout.FOLDERS, "")
check("   FOLDERS names every function that returns one", set(want) == set(layout.FOLDERS))

# a named key wins over the default, one key at a time
one = layout.resolve(load({"data": str(tmp / "lab"), "state": str(tmp / "s")}, "state.json"))
check("a named `state` moves the profile store and the host folders, nothing else", one["profiles"] == tmp / "s/profiles" and one["host"] == tmp / "s/host"
      and one["control"] == d / "state/control" and one["index"] == d / "index/index.sqlite")
one = layout.resolve(load({"data": str(tmp / "lab"), "index": str(tmp / "i/x.sqlite"), "models": str(tmp / "m")}, "idx.json"))
check("a named `index` and `models` are used as they are", one["index"] == tmp / "i/x.sqlite" and one["index_dir"] == tmp / "i" and one["models"] == tmp / "m")

one = layout.resolve(load({"data": str(tmp / "lab"), "units": str(tmp / "u/units.json")}, "ws.json"))
check("a named `units` is used as it is; the Workshop's folder stays under the root", one["units"] == tmp / "u/units.json" and one["workshop"] == d / "state/workshop")
check("   there is no recordings folder: sensor recordings are runs under `runs` (RFC-0042's amendment of 2026-12-22, A6)", "recordings" not in layout.FOLDERS and not hasattr(layout, "recordings"))

# a folder named in the installation needs no root; every other one does, and the error says where to name it
named = load({"index": str(tmp / "i/x.sqlite"), "state": str(tmp / "s"), "models": str(tmp / "m")}, "noroot.json")
check("the named folders resolve without a `data`", layout.index(named) == tmp / "i/x.sqlite" and layout.state(named) == tmp / "s"
      and layout.profiles(named) == tmp / "s/profiles" and layout.models(named) == tmp / "m")
for fn in ("data", "runs", "scenes", "evaluations", "lab_state", "observatory", "control", "deploy", "nightly", "datasets"):
    try:
        getattr(layout, fn)(named)
        check(f"{fn} with no `data` is refused", False)
    except I.NotNamed as e:
        check(f"{fn} with no `data` is refused, naming the key and the file", "`data`" in str(e) and str(named.source) in str(e), str(e))
try:
    layout.index(load({}, "empty.json"))
    check("nothing named: refused", False)
except I.NotNamed as e:
    check("nothing named: refused, naming the key", "`data`" in str(e), str(e))
try:
    layout.data(None)
    check("no installation: refused", False)
except I.NotNamed as e:
    check("no installation at all: refused, naming the default file", str(I.where()) in str(e), str(e))


# a default that would start a folder empty beside the old one that holds the machine's files is refused (the old defaults of origin/main:
# <parent of data>/state/{miniview,control,deploy}, <parent of data>/nightly); the folder named, or the new one present, or no old one: no refusal
mig = tmp / "mig"
inst_mig = load({"data": str(mig / "data")}, "mig.json")
old = {"index": mig / "state/miniview/index.sqlite", "index_dir": mig / "state/miniview/index.sqlite", "observatory": mig / "state/miniview",
       "control": mig / "state/control", "deploy": mig / "state/deploy", "nightly": mig / "nightly"}
new = {"index": mig / "data/index/index.sqlite", "index_dir": mig / "data/index/index.sqlite", "observatory": mig / "data/state/observatory",
       "control": mig / "data/state/control", "deploy": mig / "data/state/deploy", "nightly": mig / "data/nightly"}
for fn in old:
    getattr(layout, fn)(inst_mig)                      # both absent: the new default, as today
check("both absent: the defaults resolve (the new folders are made by the programs that write them)", True)
for fn in old:
    old[fn].parent.mkdir(parents=True, exist_ok=True)
    old[fn].touch() if old[fn].suffix else old[fn].mkdir(exist_ok=True)
for fn in old:
    try:
        getattr(layout, fn)(inst_mig)
        check(f"{fn}: the old folder present, the new absent: refused", False)
    except layout.Unmigrated as e:
        one = str(e)
        check(f"{fn}: the old folder present, the new absent: refused in one line naming both and the guide",
              "\n" not in one and str(old[fn]) in one and str(new[fn]) in one and "docs/guides/migrate-the-layout.md" in one, one)
check("... Unmigrated is a NotNamed, so every command that turns that into its exit message does", issubclass(layout.Unmigrated, I.NotNamed))
named_mig = load({"data": str(mig / "data"), "index": str(mig / "state/miniview/index.sqlite")}, "mig-named.json")
check("a named `index` is used as it is, old folder or not", layout.index(named_mig) == old["index"] and layout.index_dir(named_mig) == mig / "state/miniview")
for fn in old:
    new[fn].parent.mkdir(parents=True, exist_ok=True)
    new[fn].touch() if new[fn].suffix else new[fn].mkdir(exist_ok=True)
check("the new folder present: used, whatever the old one holds", all(getattr(layout, fn)(inst_mig) == (new[fn].parent if fn == "index_dir" else new[fn]) for fn in old))

from runfile import catalog, index  # noqa: E402

check("catalog.evaluations_folder is the layout's", catalog.evaluations_folder(d) == layout.evaluations(root))
os.environ.pop("OBSERVATORY_INDEX", None)
os.environ[I.ENV] = str(root.source)
check("the index's default: the installation's `index`, else the layout's", index.default_index() == layout.index(root), index.default_index())
os.environ[I.ENV] = str(operator.source)
check("   the operator's shape: the `index` it names", index.default_index() == operator.index, index.default_index())
check.done()
