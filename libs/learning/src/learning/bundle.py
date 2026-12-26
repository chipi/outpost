"""The bundle (RFC-0057 section 5): a folder whose `manifest.json` lists every other file with its sha256,

    {"bundle": 1, "kind": "result", "files": {"<relative path>": "<sha256>", ...}}

Its identity is the sha256 of the manifest's canonical JSON; `manifest.json` itself is not in `files`. `kind` is `result` (what a trainer brings back) or `job`
(what the lab sends it). It is not RFC-0052's sealed cache bundle, which has no layout yet.

Refused: an absolute path, a `..`, a backslash, a symlink anywhere (listed or not), a file the manifest does not list, a listed file that is missing or whose hash
differs, a file or a total over the caps, a suffix off the allow-list. A `.pt` is a pickle: it is hashed like any file and never opened here or anywhere in the
lab. `safe_extract` takes a `.tar` apart under the same rules. Standard library only."""

import json
import os
import tarfile
from dataclasses import dataclass
from pathlib import Path, PurePosixPath

from .errors import BundleError
from .ids import canonical_json, doc_sha256, file_sha256, is_sha256

MANIFEST = "manifest.json"
VERSION = 1
KINDS = ("result", "job")
MAX_BYTES = 2 << 30         # one file
MAX_TOTAL = 8 << 30         # the whole bundle
# `.onnx.json` is covered by `.json`; `.pt` is allowed to be listed (a checkpoint, stored by hash) and is never opened
ALLOWED_SUFFIXES = (".onnx", ".json", ".txt", ".log", ".rvc2", ".tar", ".pt")


@dataclass(frozen=True)
class Verified:
    manifest: dict
    sha256: str


def _safe_rel(rel, where: str) -> PurePosixPath:
    """The path as a PurePosixPath, or a BundleError: relative, no `..`, no backslash, no empty or `.` part, no NUL."""
    if not isinstance(rel, str) or not rel or "\x00" in rel or "\\" in rel or rel.startswith("/") or (len(rel) > 1 and rel[1] == ":"):
        raise BundleError("bad_path", f"{where}: {rel!r} is not a relative path inside the bundle")
    p = PurePosixPath(rel)
    if any(part in ("", ".", "..") for part in p.parts) or str(p) != rel:
        raise BundleError("bad_path", f"{where}: {rel!r} is not a plain relative path (no `..`, no `.`, no empty part)")
    return p


def _check_name(rel: str):
    # the only refusal of an ONNX's external data that is built: a file named like one beside the model (RFC-0057 section 5; the model's own bytes are not read for it)
    if rel.endswith((".data", "_data")):
        raise BundleError("external_data", f"{rel}: a file named like an ONNX model's external data; a model in a bundle is one self-contained file")
    if not rel.endswith(ALLOWED_SUFFIXES):
        raise BundleError("suffix_not_allowed", f"{rel}: a bundle holds {', '.join(ALLOWED_SUFFIXES)} files only")


def _walk(folder: Path) -> dict:
    """Every regular file under `folder` (relative posix path -> Path), refusing a symlink or anything else that is not a file or a folder."""
    found = {}
    for dirpath, dirnames, filenames in os.walk(folder, followlinks=False):
        here = Path(dirpath)
        for name in list(dirnames) + filenames:
            p = here / name
            rel = p.relative_to(folder).as_posix()
            if p.is_symlink():
                raise BundleError("symlink", f"{rel} is a symbolic link; a bundle holds regular files and folders only")
            if p.is_dir():
                continue
            if not p.is_file():
                raise BundleError("bad_member", f"{rel} is not a regular file")
            found[rel] = p
    return found


def _check_sizes(sizes: dict, max_bytes: int, max_total: int):
    for rel, n in sizes.items():
        if n > max_bytes:
            raise BundleError("too_large", f"{rel} is {n} bytes, over the {max_bytes}-byte cap for one file")
    if sum(sizes.values()) > max_total:
        raise BundleError("too_large", f"the bundle's total is {sum(sizes.values())} bytes, over the {max_total}-byte cap in all")


def manifest(folder, kind: str = "result", *, max_bytes: int = MAX_BYTES, max_total: int = MAX_TOTAL) -> dict:
    """The manifest of the files in `folder` (not written)."""
    if kind not in KINDS:
        raise BundleError("wrong_kind", f"a bundle's kind is one of {', '.join(KINDS)}, not {kind!r}")
    folder = Path(folder)
    files = _walk(folder)
    files.pop(MANIFEST, None)
    _check_sizes({rel: p.stat().st_size for rel, p in files.items()}, max_bytes, max_total)
    out = {}
    for rel, p in sorted(files.items()):
        _safe_rel(rel, "a file in the folder")
        _check_name(rel)
        out[rel] = file_sha256(p)
    return {"bundle": VERSION, "kind": kind, "files": out}


def manifest_sha256(doc: dict) -> str:
    return doc_sha256(doc)


def write_manifest_doc(folder, doc: dict) -> str:
    """Write `doc` as the folder's manifest.json; its identity."""
    (Path(folder) / MANIFEST).write_bytes(canonical_json(doc) + b"\n")
    return manifest_sha256(doc)


def write_manifest(folder, kind: str = "result", **caps) -> Verified:
    """Make the manifest of `folder` and write it there."""
    doc = manifest(folder, kind, **caps)
    return Verified(doc, write_manifest_doc(folder, doc))


def _read_manifest(folder: Path) -> dict:
    p = folder / MANIFEST
    if p.is_symlink():
        raise BundleError("symlink", f"{MANIFEST} is a symbolic link")
    if not p.is_file():
        raise BundleError("no_manifest", f"{folder} has no {MANIFEST}")
    try:
        doc = json.loads(p.read_text())
    except (ValueError, UnicodeDecodeError):
        raise BundleError("bad_manifest", f"{MANIFEST} is not JSON") from None
    if not (isinstance(doc, dict) and doc.get("bundle") == VERSION and isinstance(doc.get("files"), dict) and set(doc) == {"bundle", "kind", "files"}):
        raise BundleError("bad_manifest", f"{MANIFEST} must be {{\"bundle\": {VERSION}, \"kind\": ..., \"files\": {{path: sha256}}}} and nothing else")
    if doc["kind"] not in KINDS:
        raise BundleError("bad_manifest", f"{MANIFEST}: kind {doc['kind']!r} is not one of {', '.join(KINDS)}")
    return doc


def verify(folder, kind: str | None = "result", *, max_bytes: int = MAX_BYTES, max_total: int = MAX_TOTAL) -> Verified:
    """The folder's manifest, checked against the folder: every file listed is there with its hash, none else is, no link, within the caps. Nothing is opened but to hash it."""
    folder = Path(folder)
    if not folder.is_dir():
        raise BundleError("no_manifest", f"{folder} is not a folder")
    doc = _read_manifest(folder)
    if kind is not None and doc["kind"] != kind:
        raise BundleError("wrong_kind", f"the bundle is a {doc['kind']!r} bundle, not a {kind!r} one")
    for rel, digest in doc["files"].items():
        _safe_rel(rel, MANIFEST)
        if rel == MANIFEST:
            raise BundleError("bad_manifest", f"{MANIFEST} lists itself")
        if not is_sha256(digest):
            raise BundleError("bad_manifest", f"{MANIFEST}: the hash of {rel} is not 64 lower-case hex digits")
        _check_name(rel)
    present = _walk(folder)
    present.pop(MANIFEST, None)
    extra = sorted(set(present) - set(doc["files"]))
    if extra:
        raise BundleError("not_in_manifest", f"{', '.join(extra)}: in the folder, not in the manifest")
    gone = sorted(set(doc["files"]) - set(present))
    if gone:
        raise BundleError("missing_file", f"{', '.join(gone)}: in the manifest, not in the folder")
    _check_sizes({rel: p.stat().st_size for rel, p in present.items()}, max_bytes, max_total)
    for rel, digest in sorted(doc["files"].items()):
        if file_sha256(present[rel]) != digest:
            raise BundleError("hash_mismatch", f"{rel} is not the file the manifest names (its sha256 differs)")
    return Verified(doc, manifest_sha256(doc))


def safe_extract(tar_path, dest, *, max_bytes: int = MAX_BYTES, max_total: int = MAX_TOTAL) -> list:
    """Take a tar apart under `dest`: regular files and folders only, each path relative with no `..`, no link of any kind, no device, within the caps. Everything is
    checked before the first byte is written, so a refused tar leaves nothing; the member names written."""
    dest = Path(dest)
    try:
        tf = tarfile.open(tar_path, "r:")
    except (tarfile.TarError, OSError) as e:
        raise BundleError("bad_tar", f"{tar_path}: not a tar ({e})") from None
    with tf:
        members, sizes = [], {}
        for m in tf:
            _safe_rel(m.name.rstrip("/") if m.isdir() else m.name, "tar member")
            if m.issym() or m.islnk():
                raise BundleError("symlink", f"tar member {m.name} is a link")
            if not (m.isfile() or m.isdir()):
                raise BundleError("bad_member", f"tar member {m.name} is not a regular file or a folder")
            if m.isfile():
                sizes[m.name] = m.size
            members.append(m)
        _check_sizes(sizes, max_bytes, max_total)
        file_names = {m.name for m in members if m.isfile()}
        for m in members:
            clash = [str(p) for p in PurePosixPath(m.name).parents if str(p) in file_names]
            if clash:
                raise BundleError("bad_member", f"tar member {m.name} sits under {clash[0]}, which is a file")
        written = []
        try:
            for m in members:
                target = dest / m.name
                if m.isdir():
                    target.mkdir(parents=True, exist_ok=True)
                    continue
                target.parent.mkdir(parents=True, exist_ok=True)
                src = tf.extractfile(m)
                with open(target, "wb") as out:
                    for chunk in iter(lambda: src.read(1 << 20), b""):
                        out.write(chunk)
                written.append(m.name)
        except OSError as e:
            raise BundleError("bad_member", f"the tar cannot be written under {dest}: {e.strerror or e}") from None
    return written
