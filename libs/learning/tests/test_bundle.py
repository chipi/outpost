"""The result bundle (RFC-0057 section 5): a manifest of every file's sha256, its identity, and the refusals that keep a hostile folder or tar out:
a tampered hash, an extra file, `..` or an absolute path, a symlink, a size over the cap, a suffix off the allow-list; a `.pt` (a pickle) is hashed and
never opened, proved by a pickle that would write a marker file.
Run: cd libs/learning && uv run python tests/test_bundle.py"""

import io
import os
import subprocess
import sys
import tarfile
from pathlib import Path

from helpers import Checks, scratch
from learning import bundle, synthetic
from learning.errors import BundleError

check = Checks("BUNDLE")
tmp = scratch("learning-bundle-")


def refused(fn, code, *words):
    try:
        fn()
    except BundleError as e:
        return e.code == code and all(w in str(e) for w in words), f"{e.code}: {e}"
    return False, "not refused"


good = synthetic.make_result(tmp / "good")
man = bundle.verify(good.folder)
check("a good bundle verifies, and its identity is the sha256 of the canonical manifest", man.sha256 == good.bundle_sha256 and man.manifest["kind"] == "result"
      and man.manifest["bundle"] == 1 and "manifest.json" not in man.manifest["files"], man.sha256)
check("the manifest lists each file by relative path and sha256", set(man.manifest["files"]) >= {"result.json", "curves.json", f"{good.sha}.onnx", f"{good.sha}.onnx.json"})
again = bundle.manifest(good.folder)
check("a second manifest of the same folder is the same manifest", again == man.manifest)
check("a bundle's manifest of another kind is refused when kind is asked", *refused(lambda: bundle.verify(good.folder, kind="job"), "wrong_kind"))

t = synthetic.make_result(tmp / "tamper")
(t.folder / "curves.json").write_text('{"tampered": true}')
check("must fail: a tampered file (its hash is not the manifest's)", *refused(lambda: bundle.verify(t.folder), "hash_mismatch", "curves.json"))

e = synthetic.make_result(tmp / "extra")
(e.folder / "extra.txt").write_text("not in the manifest")
check("must fail: a file the manifest does not list", *refused(lambda: bundle.verify(e.folder), "not_in_manifest", "extra.txt"))

m = synthetic.make_result(tmp / "missing")
(m.folder / "train.log").unlink()
check("must fail: a file the manifest lists and the folder lacks", *refused(lambda: bundle.verify(m.folder), "missing_file", "train.log"))

n = synthetic.make_result(tmp / "nomanifest", write_manifest=False)
check("must fail: no manifest.json", *refused(lambda: bundle.verify(n.folder), "no_manifest"))

for label, path in (("a `..` path", "../escape.txt"), ("an absolute path", "/etc/passwd.txt"), ("a path through a `..`", "sub/../../x.txt"), ("a backslash path", "a\\b.txt")):
    d = synthetic.make_result(tmp / ("path-" + str(abs(hash(path)))))
    doc = bundle.manifest(d.folder)
    doc["files"][path] = "0" * 64
    bundle.write_manifest_doc(d.folder, doc)
    check(f"must fail: {label} in the manifest", *refused(lambda d=d: bundle.verify(d.folder), "bad_path"))

s = synthetic.make_result(tmp / "symlink")
os.symlink("/etc/hostname", s.folder / "link.txt")
check("must fail: a symlink in the folder, even one the manifest does not list", *refused(lambda: bundle.verify(s.folder), "symlink", "link.txt"))
sd = synthetic.make_result(tmp / "symdir")
(tmp / "elsewhere").mkdir(exist_ok=True)
os.symlink(tmp / "elsewhere", sd.folder / "sub")
check("must fail: a symlinked folder", *refused(lambda: bundle.verify(sd.folder), "symlink", "sub"))
check("must fail: a manifest of a folder with a symlink cannot be made either", *refused(lambda: bundle.manifest(s.folder), "symlink"))

big = synthetic.make_result(tmp / "big")
check("must fail: a file over the per-file cap", *refused(lambda: bundle.verify(big.folder, max_bytes=100), "too_large"))
check("must fail: a bundle over the total cap", *refused(lambda: bundle.verify(big.folder, max_total=300), "too_large", "total"))
check("the default caps are 2 GiB a file and 8 GiB in all", bundle.MAX_BYTES == 2 << 30 and bundle.MAX_TOTAL == 8 << 30)

x = synthetic.make_result(tmp / "suffix", extra_files={"run.sh": b"#!/bin/sh\n"})
check("must fail: a suffix off the allow-list (.sh)", *refused(lambda: bundle.verify(x.folder), "suffix_not_allowed", "run.sh"))
for ok_name in ("a.txt", "a.log", "a.json", "a.rvc2", "a.tar"):
    ok = synthetic.make_result(tmp / ("ok-" + ok_name), extra_files={ok_name: b"x"})
    check(f"the allow-list lets {ok_name} through", bundle.verify(ok.folder).sha256 == ok.bundle_sha256)

lst = synthetic.make_result(tmp / "listed")
doc = bundle.manifest(lst.folder)
doc["files"]["manifest.json"] = "0" * 64
bundle.write_manifest_doc(lst.folder, doc)
check("must fail: a manifest that lists manifest.json", *refused(lambda: bundle.verify(lst.folder), "bad_manifest"))


# a tar: the safe extract
def tar_of(path: Path, members) -> Path:
    with tarfile.open(path, "w") as tf:
        for name, kind, data in members:
            ti = tarfile.TarInfo(name)
            if kind == "file":
                ti.size = len(data)
                tf.addfile(ti, io.BytesIO(data))
            elif kind == "symlink":
                ti.type, ti.linkname = tarfile.SYMTYPE, data
                tf.addfile(ti)
            elif kind == "hardlink":
                ti.type, ti.linkname = tarfile.LNKTYPE, data
                tf.addfile(ti)
            elif kind == "dir":
                ti.type = tarfile.DIRTYPE
                tf.addfile(ti)
            elif kind == "fifo":
                ti.type = tarfile.FIFOTYPE
                tf.addfile(ti)
    return path


names = bundle.safe_extract(tar_of(tmp / "good.tar", [("a/b.txt", "file", b"hello"), ("c.json", "file", b"{}")]), tmp / "out-good")
check("a good tar extracts under the destination", (tmp / "out-good/a/b.txt").read_bytes() == b"hello" and sorted(names) == ["a/b.txt", "c.json"], names)
for label, members, code in (("a `..` member", [("../escape.txt", "file", b"x")], "bad_path"),
                             ("an absolute member", [("/etc/escape.txt", "file", b"x")], "bad_path"),
                             ("a member through `..`", [("a/../../escape.txt", "file", b"x")], "bad_path"),
                             ("a symlink member", [("l", "symlink", "/etc/passwd")], "symlink"),
                             ("a hard link member", [("h", "hardlink", "a.txt")], "symlink"),
                             ("a device-like (fifo) member", [("f", "fifo", b"")], "bad_member")):
    dest = tmp / ("out-" + code + str(abs(hash(label))))
    check(f"must fail: a tar with {label}", *refused(lambda members=members, dest=dest: bundle.safe_extract(tar_of(tmp / f"t{abs(hash(label))}.tar", members), dest), code))
    check(f"   and nothing was extracted: {label}", not dest.exists() or not any(dest.rglob("*")), list(dest.rglob("*")) if dest.exists() else "")
check("must fail: a tar member over the size cap", *refused(lambda: bundle.safe_extract(tar_of(tmp / "bigtar.tar", [("a.txt", "file", b"x" * 200)]), tmp / "out-big", max_bytes=100), "too_large"))
check("must fail: a tar over the total cap", *refused(lambda: bundle.safe_extract(tar_of(tmp / "bigtar2.tar", [("a.txt", "file", b"x" * 80), ("b.txt", "file", b"x" * 80)]),
                                                                                     tmp / "out-big2", max_bytes=100, max_total=120), "too_large"))

# a .pt is a pickle: hashed, never opened
marker = tmp / "pickle-was-run.marker"
payload = tmp / "payload.pt"
payload.write_bytes(synthetic.pickle_that_writes(marker))
live = subprocess.run([sys.executable, "-c", f"import pickle; pickle.load(open({str(payload)!r}, 'rb'))"], capture_output=True)
check("the payload is live: loading it (here, in a subprocess, beside the lab) does write the marker", marker.exists() and live.returncode == 0, live.stderr[-200:])
marker.unlink()
p = synthetic.make_result(tmp / "pt", checkpoint=payload.read_bytes())
man = bundle.verify(p.folder)
check("a .pt in a bundle is hashed in the manifest", man.manifest["files"][p.checkpoint_name] == p.checkpoint_sha256)
bundle.manifest(p.folder)
check("the .pt was never opened as a pickle: the marker file is absent after verify and manifest", not marker.exists())

# L1: a tar whose members collide, or a destination that is no folder, is a refusal, not an OSError
check("must fail: a file member and then a path under it", *refused(lambda: bundle.safe_extract(tar_of(tmp / "clash.tar", [("a", "file", b"x"), ("a/b.txt", "file", b"y")]), tmp / "out-clash"), "bad_member"))
(tmp / "afile").write_text("not a folder")
check("must fail: a destination that is a file (an OSError while writing)", *refused(lambda: bundle.safe_extract(tar_of(tmp / "ok2.tar", [("c.txt", "file", b"x")]), tmp / "afile"), "bad_member"))

check.done()
