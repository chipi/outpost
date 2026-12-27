"""The imported training runs (RFC-0057 step 3, PRD-005 FR7): `<data>/training/<job id>/`, read only.

`outpost-runner model import --bundle` writes each folder: the result bundle verbatim (`result.json`, `curves.json`, the model and its sidecar, a log, a `.pt` if
the trainer sent one) and `receipt.json`. This module reads three of those files, `receipt.json`, `result.json` and `curves.json`, and nothing else: no `.pt` (a
pickle) is ever opened and no tfevents is parsed. The Observatory may not import `learning`, so the shapes are read here as the contract names them
(libs/learning/CONTRACT.md); a file that does not have them makes the folder damaged, a coded error that the list reports and goes on past.

What a trainer says about itself (`trainer_metrics`, `reported_hardware`) is passed on labelled as the trainer's own words: the lab did not check it."""

import json
import re
from pathlib import Path

JOB_ID = re.compile(r"^[0-9a-f]{64}$")        # a job's id: sha256 of its canonical json (libs/learning ids)
MAX_BYTES = 32 * 1024 * 1024                    # a JSON file larger than this is not read: a curves file is a few hundred KB
TRAINER_WORDS = "the trainer's own words; the lab did not check them"
STATES = ("done", "stopped_with_checkpoint", "interrupted", "failed")


def training_folder(data: Path) -> Path:
    """<data>/training, as runfile.layout.training has it for a data folder that came from a flag or the environment."""
    return Path(data) / "training"


def valid_id(jid) -> bool:
    return isinstance(jid, str) and bool(JOB_ID.match(jid))


class NotFound(Exception):
    pass


class Damaged(Exception):
    """A training folder this reader cannot make sense of; `code` is one of: unreadable, bad_json, bad_shape, wrong_job."""

    def __init__(self, code: str, why: str):
        super().__init__(why)
        self.code = code


def _no_constant(name: str):
    raise ValueError(f"{name} is not a JSON number")


def _read(folder: Path, name: str):
    p = folder / name
    if p.is_symlink():
        raise Damaged("unreadable", f"{name} is a link")
    if not p.is_file():                         # a FIFO or a device would block the reader; a missing file is told below
        if p.exists():
            raise Damaged("unreadable", f"{name} is not a regular file")
    try:
        if p.stat().st_size > MAX_BYTES:
            raise Damaged("unreadable", f"{name} is over {MAX_BYTES} bytes")
        text = p.read_text(encoding="utf-8")
    except FileNotFoundError:
        raise Damaged("unreadable", f"{name} is missing") from None
    except (OSError, UnicodeDecodeError) as e:
        raise Damaged("unreadable", f"{name} cannot be read: {e}") from None
    try:
        return json.loads(text, parse_constant=_no_constant)       # NaN and Infinity are not JSON: a reader that served them would break the page's own parser
    except RecursionError:
        raise Damaged("bad_json", f"{name} is nested too deeply") from None
    except ValueError as e:
        raise Damaged("bad_json", f"{name} is not JSON: {e}") from None


def _text_or_absent(doc: dict, where: str, *keys) -> None:
    for k in keys:
        if k in doc and not isinstance(doc[k], str):
            raise Damaged("bad_shape", f"{where} has a {k!r} that is not text")


def _obj(doc, where: str, **need) -> dict:
    """`doc` (the file or part `where`) as a dict whose keys `need` (key: type) are present with that type."""
    if not isinstance(doc, dict):
        raise Damaged("bad_shape", f"{where} is not an object")
    for k, t in need.items():
        if not isinstance(doc.get(k), t) or (t is str and not doc[k]):
            raise Damaged("bad_shape", f"{where} has no {k!r} of the right kind")
    return doc


def read(data: Path, jid: str) -> dict:
    """The training run `jid`: {job_id, receipt, result, curves}, each as its file holds it. NotFound for a folder that is not there; Damaged for one that cannot be read."""
    if not valid_id(jid):
        raise NotFound(f"no training run {jid!r}")
    folder = training_folder(data) / jid
    if folder.is_symlink() or not folder.is_dir():
        raise NotFound(f"no training run {jid!r}")
    receipt = _obj(_read(folder, "receipt.json"), "receipt.json", job_id=str, model_sha256=str, imported_at=str)
    result = _obj(_read(folder, "result.json"), "result.json", job_id=str, state=str, late=bool, trainer=dict, recipe=dict, lock_sha256=str)
    _obj(result["trainer"], "result.json trainer", name=str, kind=str)
    _text_or_absent(result["trainer"], "result.json trainer", "owner")
    _text_or_absent(receipt, "receipt.json", "robot", "layer", "caller", "bundle_sha256")
    if "models_written" in receipt and not isinstance(receipt["models_written"], bool):
        raise Damaged("bad_shape", "receipt.json has a 'models_written' that is not true or false")
    if result["state"] not in STATES:
        raise Damaged("bad_shape", f"result.json's state {result['state']!r} is not one of {', '.join(STATES)}")
    if receipt["job_id"] != jid or result["job_id"] != jid:
        raise Damaged("wrong_job", f"the folder is {jid} but its receipt names {receipt['job_id']} and its result {result['job_id']}")
    curves = _read(folder, "curves.json")
    if not isinstance(curves, dict):
        raise Damaged("bad_shape", "curves.json is not an object")
    return {"job_id": jid, "receipt": receipt, "result": result, "curves": curves}


def _words(value):
    return None if value is None else {"label": TRAINER_WORDS, "by": "trainer", "value": value}


def detail(data: Path, jid: str) -> dict:
    """One training run for the API. `trainer_metrics` and `reported_hardware` are wrapped in {label, by, value}; everything else is as it was written."""
    run = read(data, jid)
    result = run["result"]
    own = {k: v for k, v in result.items() if k not in ("recipe", "lock_sha256", "trainer_metrics", "reported_hardware")}
    return {"job_id": jid, "receipt": run["receipt"], "model_stored": model_stored(run["receipt"]), "model_note": detail_note(run["receipt"]), "result": own, "recipe": result["recipe"], "lock_sha256": result["lock_sha256"], "curves": run["curves"],
            "trainer_metrics": _words(result.get("trainer_metrics")), "reported_hardware": _words(result.get("reported_hardware"))}


def model_stored(receipt: dict):
    """True: the import's model is in models/. False: not yet (the import is still running) or the import stopped before it was (receipt.json's `models_written`). None: a receipt from before the field, which
    says nothing either way and is not read as unwritten."""
    return receipt.get("models_written")


NOT_STORED = ("The model is not stored yet: the import is still running (a large model takes a while), or it stopped before the model reached models/. Until it is stored the "
              "navigator cannot load it. Running the same import again (`outpost-runner model import --bundle DIR --confirm`) finishes it.")
NOT_STATED = "This receipt was written before the import recorded whether the model was stored; it does not say."


def detail_note(receipt: dict):
    stored = model_stored(receipt)
    return NOT_STORED if stored is False else NOT_STATED if stored is None else None


PREVIEW = "Train/mean_reward"
PREVIEW_POINTS = 60


def preview(curves: dict):
    """The curve a list draws small: the run's mean reward, else its first curve that is pairs, thinned to about PREVIEW_POINTS with its last point kept. {name, count, points} or None."""
    ok = lambda c: isinstance(c, list) and c and all(isinstance(p, list) and len(p) == 2 and all(isinstance(v, (int, float)) and not isinstance(v, bool) for v in p) for p in c)
    name = PREVIEW if ok(curves.get(PREVIEW)) else next((k for k, c in curves.items() if ok(c)), None)
    if name is None:
        return None
    c = curves[name]
    step = -(-len(c) // PREVIEW_POINTS)
    points = c[::step] + ([c[-1]] if (len(c) - 1) % step else [])
    return {"name": name, "count": len(c), "points": points}


def row(run: dict) -> dict:
    result, receipt = run["result"], run["receipt"]
    return {"job_id": run["job_id"], "damaged": False, "state": result["state"], "late": result["late"],
            "trainer": {"name": result["trainer"]["name"], "kind": result["trainer"]["kind"]}, "owner": result["trainer"].get("owner"),
            "imported_at": receipt["imported_at"], "model_sha256": receipt["model_sha256"], "robot": receipt.get("robot"), "layer": receipt.get("layer"),
            "model_stored": model_stored(receipt), "preview": preview(run["curves"])}


def listing(data: Path) -> dict:
    """{training: [row, ...] newest import first, damaged rows last}; a folder that cannot be read is a row of {job_id, damaged: true, code, why}. A folder whose name is
    not a job id (a staging folder of an import in progress, `.<id>.xxxx`) is not a run and is not listed."""
    root = training_folder(data)
    rows = []
    for p in sorted(root.iterdir()) if root.is_dir() else []:
        if not valid_id(p.name) or p.is_symlink() or not p.is_dir():
            continue
        try:
            rows.append(row(read(data, p.name)))
        except Damaged as e:
            rows.append({"job_id": p.name, "damaged": True, "code": e.code, "why": str(e)})
    rows.sort(key=lambda r: r.get("imported_at") or "", reverse=True)      # sorted() above made job id the tie-break; reverse keeps equal rows in order
    rows.sort(key=lambda r: r["damaged"])
    return {"training": rows}
