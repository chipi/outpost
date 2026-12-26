"""The Workshop's datasets, W1c Label (RFC-0056 sections 1 and 2): a person's decisions on a held frame, kept on the Workshop machine as a draft and its frozen, numbered revisions.

Where: `<data>/datasets/<name>/` (`runfile.layout.data`): `draft.json` (the working list, no identity), `rev-<N>.json` (a frozen manifest, never edited) and `frames/<sha256>.jpg` (the bytes the page
uploaded, never re-encoded). A revision's identity is the sha256 of its canonical form (RFC-0052 section 4, `outpost_modelgate.canonical_json`, the one function): the file IS those canonical bytes, so
`sha256(file)` is the identity and anyone can check it. A fix is a new revision.

What this module decides (each is one place to change):
 - a saved frame is `{sha256, unit, stream, width, height, encoding, color_order, captured_at_ns, people_checked, recording, split, device_detections, boxes, rejected}`; saving a frame again replaces
   its entry in place (a relabel) and the next freeze has another sha256;
 - only accepted boxes are labels: `boxes` hold them, `rejected` holds the proposals a person turned down (recorded negatives, never exported as "no object here");
 - export is a zip of one revision as COCO or YOLO, both with first-appearance class ids, a fixed timestamp for every member (the same revision is the same bytes), and a README that says what it dropped;
 - a `heldout/` target is the blind set's (RFC-0056 section 1): this module refuses it and builds no way to make one."""
import json
import math
import os
import re
import tempfile
import threading
import zipfile
from io import BytesIO
from pathlib import Path

from outpost_modelgate import canonical_json
from outpost_modelgate.canon import sha256_hex

from .desk import atomic_write

NAME = re.compile(r"[a-z0-9][a-z0-9._-]{0,63}")   # lower case only: Foo and foo must not share a folder on a case-insensitive volume
SHA = re.compile(r"[0-9a-f]{64}")
REV_FILE = re.compile(r"rev-([1-9][0-9]*)\.json")
MAX_BOXES = 200
MAX_CLASS_CHARS = 200
ZIP_DATE = (1980, 1, 1, 0, 0, 0)
COLOR_ORDER = "rgb"   # the page's JPEG is its colour canvas's: a browser decodes and encodes it as RGB


class DatasetError(Exception):
    def __init__(self, status: int, code: str, message: str):
        super().__init__(message)
        self.status, self.code, self.message = status, code, message


def blind(target) -> bool:
    """Whether `target` names a held-out set (`heldout/<name>`): labelled blind, so no proposal may be shown on it (RFC-0056 section 1)."""
    return isinstance(target, str) and target.strip().lower().split("/")[0] == "heldout"


def check_name(name) -> str:
    if blind(name):
        raise DatasetError(409, "blind_set", "a held-out set is labelled blind: a model's proposal is never shown on one, and this Workshop has no way to make one")
    if not (isinstance(name, str) and NAME.fullmatch(name)):
        raise DatasetError(400, "bad_request", "a dataset's name is 1 to 64 lower-case letters, digits, dots, underscores or hyphens, and starts with a letter or a digit")
    return name


def _number(v) -> bool:
    return isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v)


def parse_boxes(raw, width: int, height: int, aliases) -> list:
    """The body's `boxes` as a list of {class, x0, y0, x1, y1, state, proposer, edited, call}, or DatasetError 400. A box lies inside the stored frame: x0 < x1 and y0 < y1 in its pixels."""
    if not (isinstance(raw, list) and len(raw) <= MAX_BOXES):
        raise DatasetError(400, "bad_request", f"boxes must be a list of at most {MAX_BOXES} boxes")
    out = []
    for i, b in enumerate(raw):
        bad = lambda why: DatasetError(400, "bad_request", f"box {i}: {why}")  # noqa: E731
        if not isinstance(b, dict):
            raise bad("must be an object")
        cls = b.get("class")
        if not (isinstance(cls, str) and cls.strip() and len(cls.strip()) <= MAX_CLASS_CHARS and cls.isprintable()):
            raise bad(f"class must be a non-empty string of printable characters (no newline or tab), at most {MAX_CLASS_CHARS}")
        if not all(_number(b.get(k)) for k in ("x0", "y0", "x1", "y1")):
            raise bad("x0, y0, x1 and y1 must be finite numbers")
        x0, y0, x1, y1 = (float(b[k]) for k in ("x0", "y0", "x1", "y1"))
        if not (0 <= x0 < x1 <= width and 0 <= y0 < y1 <= height):
            raise bad(f"must lie inside the {width} x {height} frame, with x0 < x1 and y0 < y1 (pixels of the stored picture)")
        if b.get("state") not in ("accepted", "rejected"):
            raise bad("state must be accepted or rejected")
        proposer = b.get("proposer")
        edited = b.get("edited", False)
        if not isinstance(edited, bool):
            raise bad("edited must be true or false")
        call = None
        if proposer == "person":
            if b.get("call") is not None:
                raise bad("a person's own box has no call")
            if edited:
                raise bad("a box a person drew is not edited: edited means a person moved a model's box")
            if b["state"] == "rejected":
                raise bad("a person's own box is removed, not rejected: a rejected box is a model's proposal that a person turned down")
        elif isinstance(proposer, str) and proposer.startswith("model:") and proposer[6:] in aliases:
            c = b.get("call")
            if not (isinstance(c, dict) and isinstance(c.get("request_sha256"), str) and SHA.fullmatch(c["request_sha256"])
                    and isinstance(c.get("started_at_ns"), int) and not isinstance(c.get("started_at_ns"), bool) and c["started_at_ns"] >= 0):
                raise bad("a model's box names its call: {request_sha256 (64 hex), started_at_ns}")
            call = {"request_sha256": c["request_sha256"], "started_at_ns": c["started_at_ns"]}
        else:
            raise bad(f"proposer must be person or model:<alias> with an alias of {sorted(aliases)}")
        out.append({"class": cls.strip(), "x0": x0, "y0": y0, "x1": x1, "y1": y1, "state": b["state"], "proposer": proposer, "edited": edited, "call": call})
    return out


def device_detections(held: dict):
    """What the camera's chip found on this frame, as the page showed it: {model_sha256, threshold, boxes}, or None when the unit has no detector or the page had not seen its boxes. The threshold is
    the reader's setting, which the page does not have: null. The model's checksum is what the page's viewer read from the stream, or null (never guessed)."""
    if not held["detector"] or held["boxes"] is None:
        return None
    return {"model_sha256": held.get("model_sha256"), "threshold": None,
            "boxes": [{"label": b["label"], "confidence": b["confidence"], "distance_m": b["distance_m"], **b["box"]} for b in held["boxes"]]}


def entry_of(label: str, held: dict, boxes: list, now_ns: int) -> dict:
    """The frame's entry (RFC-0056 section 1) from a held frame and the person's parsed boxes."""
    accepted, rejected = [], []
    for b in boxes:
        base = {"class": b["class"], "x0": b["x0"], "y0": b["y0"], "x1": b["x1"], "y1": b["y1"], "proposer": b["proposer"], **({"call": b["call"]} if b["call"] else {}), "edited": b["edited"]}
        if b["state"] == "accepted":
            accepted.append({**base, "confirmed_by": "operator", "confirmed_at": now_ns})
        else:
            rejected.append({**base, "rejected_by": "operator", "rejected_at": now_ns})
    return {"sha256": held["sha256"], "unit": label, "stream": "color", "width": held["width"], "height": held["height"], "encoding": "jpeg", "color_order": COLOR_ORDER,
            "captured_at_ns": held["captured_at_ns"], "people_checked": {"by": "operator", "at": now_ns}, "recording": None, "split": None,
            "device_detections": device_detections(held), "boxes": accepted, "rejected": rejected}


def counts(frames: list) -> dict:
    classes = {}
    for f in frames:
        for b in f["boxes"]:
            classes[b["class"]] = classes.get(b["class"], 0) + 1
    return {"frames": len(frames), "accepted": sum(len(f["boxes"]) for f in frames), "rejected": sum(len(f["rejected"]) for f in frames), "classes": classes}


class Datasets:
    def __init__(self, root: Path, clock_ns):
        self.root = Path(root)      # runfile.layout.datasets
        self._clock_ns = clock_ns
        self._lock = threading.Lock()

    @staticmethod
    def usable(root) -> bool:
        """Whether the datasets folder `root` sits in a real data folder this process can write in. A real data folder has `runs/` (a deploy makes it and every recording
        lands there); a folder Docker made only as the parent of the Workshop's state mount (`<data>/state/workshop`) does not, though a container running as root can write in
        it, and datasets kept there would be lost when the container is recreated. So the deployed container, which mounts no data folder, offers no Label whoever it runs as."""
        data = Path(root).parent
        return (data / "runs").is_dir() and os.access(data, os.W_OK | os.X_OK) and (not Path(root).exists() or os.access(root, os.W_OK | os.X_OK))

    @staticmethod
    def off_reason(root):
        """A sentence for the one case where Label is off and the person would not know why: the data folder is there and can be written, and has no `runs/` (a fresh one).
        None otherwise, the deployed container's no data folder included: that is the normal case there."""
        data = Path(root).parent
        if data.is_dir() and os.access(data, os.W_OK | os.X_OK) and not (data / "runs").is_dir():
            return f"Label is off: the data folder {data} has no runs/ folder, which is what marks it as a real data folder; make it (mkdir {data / 'runs'}) and restart the Workshop to turn Label on"
        return None

    def _dir(self, name: str) -> Path:
        return self.root / name

    def _exists(self, name: str) -> Path:
        d = self._dir(name)
        self._check_dir(d)
        if not d.is_dir():
            raise DatasetError(404, "no_such_dataset", f"no dataset {name!r} on this machine")
        return d

    @staticmethod
    def _damaged(d: Path, what: str) -> DatasetError:
        return DatasetError(500, "dataset_damaged", f"the dataset {d.name!r} is damaged: {what}; nothing was changed")

    def _check_dir(self, d: Path) -> None:
        if d.is_symlink():   # a linked folder could put a dataset anywhere: it is refused, not followed
            raise self._damaged(d, "its folder is a symbolic link, which this Workshop does not follow")

    def _draft(self, d: Path) -> dict:
        self._check_dir(d)
        try:
            doc = json.loads((d / "draft.json").read_text(encoding="utf-8"))
            if not (isinstance(doc, dict) and isinstance(doc.get("frames"), list)):
                raise ValueError("no frames list")
            return doc
        except FileNotFoundError:
            return {"dataset": d.name, "frames": []}
        except (ValueError, OSError):
            raise self._damaged(d, "draft.json is not readable as a draft") from None

    def _rev_doc(self, d: Path, n: int, raw: bytes) -> dict:
        try:
            doc = json.loads(raw)
            counts(doc["frames"])
            return doc
        except (ValueError, KeyError, TypeError):
            raise self._damaged(d, f"rev-{n}.json is not readable as a revision") from None

    def _revs(self, d: Path) -> list:
        """[(rev, bytes)] of the frozen revisions, oldest first."""
        out = []
        for p in d.glob("rev-*.json"):
            m = REV_FILE.fullmatch(p.name)
            if m:
                out.append((int(m.group(1)), p.read_bytes()))
        return sorted(out)

    def _write(self, fn):
        try:
            return fn()
        except OSError as e:
            raise DatasetError(500, "dataset_not_written", f"the Workshop could not write the dataset ({e.strerror}); nothing was saved") from None

    # ---- save ----
    def save(self, label: str, name: str, held: dict, boxes: list) -> dict:
        """Put the person's decisions on a held frame into the draft of `name` (made at the first save): the frame's bytes under frames/, its entry replacing an earlier one of the same picture. Refuses a frame
        with no accepted box (422 `nothing_accepted`): a frame with nothing in it is not saved (RFC-0056 open question 2)."""
        if not any(b["state"] == "accepted" for b in boxes):
            raise DatasetError(422, "nothing_accepted", "a frame with no accepted box is not saved: accept or draw a box first (there is no \"no objects\" save yet)")
        now = self._clock_ns()
        entry = entry_of(label, held, boxes, now)

        def go():
            with self._lock:
                d = self._dir(name)
                self._check_dir(d)
                self.root.mkdir(mode=0o700, exist_ok=True)
                d.mkdir(mode=0o700, exist_ok=True)   # a parent that `parents=True` makes takes the default mode, so each level is made here
                (d / "frames").mkdir(mode=0o700, exist_ok=True)
                jpg = d / "frames" / f"{held['sha256']}.jpg"
                if not jpg.exists():
                    atomic_write(jpg, held["jpeg"])
                draft = self._draft(d)
                frames = draft["frames"]
                at = next((i for i, f in enumerate(frames) if f["sha256"] == held["sha256"]), None)
                if at is None:
                    frames.append(entry)
                else:
                    frames[at] = entry
                atomic_write(d / "draft.json", (json.dumps({"dataset": name, "frames": frames}, indent=1, ensure_ascii=False) + "\n").encode("utf-8"))
                return at is not None, counts(frames)
        replaced, c = self._write(go)
        return {"dataset": name, "frame": entry, "replaced": replaced, "draft": c}

    # ---- read ----
    def listing(self) -> dict:
        """Every dataset (not the blind sets: those are `heldout/`, never listed here) with its draft's counts and its revisions."""
        out = []
        with self._lock:
            names = sorted(p.name for p in self.root.iterdir() if p.is_dir() and NAME.fullmatch(p.name)) if self.root.is_dir() else []
            for n in names:
                try:
                    out.append(self._summary(n))
                except DatasetError as e:   # one bad dataset does not hide the others
                    out.append({"name": n, "damaged": True, "error": e.message})
        return {"datasets": out}

    def _summary(self, name: str) -> dict:
        d = self._dir(name)
        frames = self._draft(d)["frames"]
        try:
            units = sorted({f["unit"] for f in frames})
            counts(frames)
        except (KeyError, TypeError):
            raise self._damaged(d, "draft.json has frames that are not entries") from None
        revs = []
        for n, raw in self._revs(d):
            doc = self._rev_doc(d, n, raw)
            revs.append({"rev": n, "sha256": sha256_hex(raw), **{k: v for k, v in counts(doc["frames"]).items() if k != "classes"}})
        return {"name": name, "units": units, "draft": counts(frames), "revisions": revs}

    def get(self, name: str) -> dict:
        check_name(name)
        with self._lock:
            self._exists(name)
            return {**self._summary(name), "frames": [{"sha256": f["sha256"], "unit": f["unit"], "accepted": len(f["boxes"]), "rejected": len(f["rejected"])} for f in self._draft(self._dir(name))["frames"]]}

    # ---- freeze ----
    def freeze(self, name: str) -> dict:
        """The draft as the next numbered revision. `409 empty_draft` when it holds no frame. The file is the canonical bytes of {dataset, rev, frames}; its sha256 is the revision's identity."""
        check_name(name)

        def go():
            with self._lock:
                d = self._exists(name)
                frames = self._draft(d)["frames"]
                if not frames:
                    raise DatasetError(409, "empty_draft", f"the draft of {name} has no frame: label one first (nothing was frozen)")
                revs = self._revs(d)
                n = revs[-1][0] + 1 if revs else 1
                raw = canonical_json({"dataset": name, "rev": n, "frames": frames})
                self._create_exclusive(d / f"rev-{n}.json", raw, n)
                return {"dataset": name, "rev": n, "sha256": sha256_hex(raw), **{k: v for k, v in counts(frames).items() if k != "classes"}}
        return self._write(go)

    @staticmethod
    def _create_exclusive(target: Path, raw: bytes, n: int) -> None:
        """Write `raw` to `target` only if nothing is there: a temp file linked into place (link fails if the name exists), so a second process cannot overwrite a revision."""
        fd, tmp = tempfile.mkstemp(prefix=f".{target.name}.", suffix=".tmp", dir=target.parent)
        try:
            with os.fdopen(fd, "wb") as f:
                f.write(raw)
                f.flush()
                os.fsync(f.fileno())
            try:
                os.link(tmp, target)
            except FileExistsError:
                raise DatasetError(409, "revision_exists", f"rev-{n} is already there: a revision is never edited; nothing was written") from None
        finally:
            os.unlink(tmp)

    # ---- export ----
    def export(self, name: str, rev, fmt) -> tuple:
        """(zip bytes, file name) of a frozen revision as COCO or YOLO. Only accepted boxes are labels: the rejected ones are dropped, and the README says how many."""
        check_name(name)
        if fmt not in ("coco", "yolo"):
            raise DatasetError(400, "bad_request", "format must be coco or yolo")
        try:
            number = int(rev)
            if number < 1 or str(number) != str(rev):
                raise ValueError
        except (TypeError, ValueError):
            raise DatasetError(400, "bad_request", "rev must be the number of a frozen revision (1, 2, ...)") from None
        with self._lock:
            d = self._exists(name)
            raw = dict(self._revs(d)).get(number)
            if raw is None:
                raise DatasetError(404, "no_such_revision", f"{name} has no revision {number}: freeze the draft to make one")
            doc = self._rev_doc(d, number, raw)
            images = {}
            for f in doc["frames"]:
                try:
                    images[f["sha256"]] = (d / "frames" / f"{f['sha256']}.jpg").read_bytes()
                except OSError:
                    raise DatasetError(500, "dataset_damaged", f"the picture {f['sha256']} of {name} rev {number} is not in frames/") from None
        sha = sha256_hex(raw)
        classes = []
        for f in doc["frames"]:
            for b in f["boxes"]:
                if b["class"] not in classes:
                    classes.append(b["class"])
        dropped = sum(len(f["rejected"]) for f in doc["frames"])
        buf = BytesIO()
        with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
            def put(path, data):
                zi = zipfile.ZipInfo(path, ZIP_DATE)
                zi.compress_type = zipfile.ZIP_DEFLATED
                zi.external_attr = 0o644 << 16
                z.writestr(zi, data)
            for f in doc["frames"]:
                put(f"images/{f['sha256']}.jpg", images[f["sha256"]])
            if fmt == "coco":
                imgs, anns = [], []
                for i, f in enumerate(doc["frames"], 1):
                    imgs.append({"id": i, "file_name": f"images/{f['sha256']}.jpg", "width": f["width"], "height": f["height"]})
                    for b in f["boxes"]:
                        w, h = b["x1"] - b["x0"], b["y1"] - b["y0"]
                        anns.append({"id": len(anns) + 1, "image_id": i, "category_id": classes.index(b["class"]) + 1, "bbox": [b["x0"], b["y0"], w, h], "area": w * h, "iscrowd": 0})
                put("annotations.json", json.dumps({"info": {"dataset": name, "rev": number, "sha256": sha}, "images": imgs, "annotations": anns,
                                                    "categories": [{"id": i, "name": c} for i, c in enumerate(classes, 1)]}, indent=1, ensure_ascii=False) + "\n")
            else:
                put("classes.txt", "".join(c + "\n" for c in classes))
                for f in doc["frames"]:
                    W, H = f["width"], f["height"]
                    put(f"labels/{f['sha256']}.txt", "".join(
                        f"{classes.index(b['class'])} {(b['x0'] + b['x1']) / 2 / W:.6f} {(b['y0'] + b['y1']) / 2 / H:.6f} {(b['x1'] - b['x0']) / W:.6f} {(b['y1'] - b['y0']) / H:.6f}\n" for b in f["boxes"]))
            n_boxes = sum(len(f["boxes"]) for f in doc["frames"])
            put("README.txt", _readme(name, number, sha, fmt, len(doc["frames"]), n_boxes, dropped, classes))
        return buf.getvalue(), f"{name}-rev{number}-{fmt}.zip"


def _readme(name, number, sha, fmt, n_frames, n_boxes, dropped, classes) -> str:
    where = ("annotations.json (COCO: images, annotations, categories; ids from 1 in manifest order, categories in order of first appearance; bbox is [x, y, width, height] in pixels)" if fmt == "coco"
             else "labels/<sha256>.txt, one line a box: `class cx cy w h`, centre and size as shares of the picture (0 to 1), class an index into classes.txt (from 0, in order of first appearance)")
    return (f"Dataset {name}, revision {number}, sha256 {sha}\n"
            f"The sha256 is the Workshop's own identity of this revision (its canonical form, RFC-0052 section 4). This is an export of it as {fmt.upper()}: {n_frames} pictures, {n_boxes} boxes, {len(classes)} classes.\n\n"
            f"Pictures: images/<sha256>.jpg, the bytes the page uploaded, never re-encoded. Labels: {where}\n\n"
            f"Only accepted boxes are labels. {dropped} rejected box{'' if dropped == 1 else 'es'} {'was' if dropped == 1 else 'were'} NOT exported: neither format has a place for one. A rejected box is a model's proposal that a person turned down. "
            f"It does not mean there is no object there. The rejected boxes stay in the Workshop's rev-{number}.json.\n")
