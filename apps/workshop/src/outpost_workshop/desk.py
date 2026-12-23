"""The pure parts of the desk's work (V4b): the stale check of a unit against its device, which catalog page a device matches, the unit record
discovery drafts from a device, a preset's bytes and name, and the one atomic write. No network and no state of its own; `api.Workshop`
calls these with what it read."""
import datetime
import fnmatch
import hashlib
import re
import json
import math
import os
import stat
import tempfile
from pathlib import Path

PRESET_VERSION = 1


def today() -> str:
    return datetime.date.today().isoformat()


def stale_check(record: dict, identity: dict, calibration_sha256: str | None, no_calibration: bool = False) -> dict:
    """A unit record against what its device says now (RFC-0042 section 3.4: a firmware or a calibration that differs makes the unit's live
    stages stale, with the reason; a live session is never refused). `state` of each check: `same`, `differs`, `not_recorded` (the record has no
    value to compare) or `not_read` (the device gave none); only `differs` makes the unit stale. A device with no calibration at all (`no_calibration`: the reader's
    calibration is empty, as the RPLIDAR's protocol read is) has `none` for its calibration when the record holds no hash: there is nothing to compare, and a hash of
    nothing is not a check, so the firmware is the one thing compared."""
    rec_factory = record.get("factory_calibration") if isinstance(record.get("factory_calibration"), dict) else {}
    pairs = (("firmware", record.get("firmware"), identity.get("firmware") or None),
             ("calibration", rec_factory.get("sha256"), calibration_sha256 or None))
    checks, reasons = [], []
    for name, recorded, device in pairs:
        state = ("none" if no_calibration and name == "calibration" and recorded is None else
                 "not_recorded" if recorded is None else "not_read" if device is None else "same" if recorded == device else "differs")
        checks.append({"name": name, "recorded": recorded, "device": device, "state": state})
        if state == "differs":
            reasons.append(f"the device's firmware is {device}, the unit record says {recorded}" if name == "firmware"
                           else f"the device's calibration changed since the unit record's (sha256 {recorded[:12]} now {device[:12]})")
    return {"stale": bool(reasons), "reasons": reasons, "checks": checks}


def model_matches(page: dict, identity: dict) -> bool:
    """RFC-0046 section 3.4: the page's `match.model` is the device's own product string, exact or a pattern (`*`, `?`), compared without
    regard to case; `match.usb` vid and pid must agree when the device reports them."""
    m = page.get("match")
    if not isinstance(m, dict):
        return False
    model = str(identity.get("model") or "").lower()
    pattern = str(m.get("model") or "").lower()
    if not (model and (model == pattern or fnmatch.fnmatchcase(model, pattern))):
        return False
    for key, field in (("vid", "usb_vid"), ("pid", "usb_pid")):
        wanted, got = (m.get("usb") or {}).get(key), identity.get(field)
        if wanted and got and str(wanted).lower() != str(got).lower():
            return False
    return True


IMAGE_KINDS = ("image", "depth_image", "depth_confidence")   # the stream kinds that have a size in pixels


def modes_text(available: dict) -> str:
    """The modes a reader lists for each stream (`streams.list` `available`), in a sentence: "depth 848 x 480 at 30 fps (16UC1) or 640 x 480 at 15 fps; color ...". Only
    the streams of an image kind: a detections stream's size is its image's. A stream that is no image (an imu, a pose, a scan) has no size, so it shows its rate only."""
    parts = []
    for name, modes in (available or {}).items():
        if not isinstance(modes, list) or not modes or modes[0].get("kind") == "detections":
            continue
        sized = modes[0].get("kind") in IMAGE_KINDS
        parts.append(f"{name} " + " or ".join(f"{f'{m['width']} x {m['height']} ' if sized else ''}at {m['fps']} fps ({m['encoding']})" for m in modes))
    return "; ".join(parts)


def calibration_file_name(sha256: str) -> str:
    """The saved factory calibration beside the units file: the file the reader gave, named by its sha256."""
    return f"{sha256}.json"


def draft_unit(page: dict, reader: str, device: dict, calibration_sha256: str | None, available_modes: dict | None = None) -> dict:
    """The unit record filled from the device (RFC-0046 section 3.5): identity, serial, firmware, link, modes and the factory calibration with its hash. The unit
    schema (RFC-0043 section 3.3) has a field for each but the link and the modes, which go in `notes`. The label and where the unit is are the operator's to
    give, so they are not in it. Nothing is written until the operator accepts, and the calibration file is saved then (`Workshop.add_unit`)."""
    ident, link = device.get("identity") or {}, device.get("link") or {}
    notes = [f"Found by reader {reader}: {ident.get('maker')} {ident.get('model')}"]
    if ident.get("sdk"):
        notes.append(f"SDK {ident['sdk']}")
    if device.get("found_by"):
        notes.append(f"how it was found: {device['found_by']}")
    speed = link.get("usb_speed")
    if speed or link.get("port_path"):
        notes.append(f"link USB {speed or '?'} at {link.get('port_path') or 'an unknown port'}"
                     + {True: ", through a hub", False: ", direct"}.get(link.get("through_hub"), ""))
    modes = modes_text(available_modes)
    if modes:
        notes.append(f"modes offered: {modes}")
    draft = {"sensor": page["id"], "serial": ident.get("serial") or None, "hardware_revision": ident.get("hardware_revision") or None,
             "firmware": ident.get("firmware") or None, "since": today(), "acquired": None, "status": "ok", "calibration": {},
             "notes": "; ".join(notes) + "."}
    if calibration_sha256:
        draft["factory_calibration"] = {"file": f"reader {reader}: calibration.read (the hash only; no file was saved)",
                                        "sha256": calibration_sha256, "read_at": today()}
    return draft


def atomic_write(path: Path, data: bytes) -> None:
    """Write beside the target, flush it to disk, then rename over it: a reader sees the old file or the new, never half of one. The new file has
    the old one's mode (mkstemp makes 0600), and a path that is a symlink is written through to its target: renaming over the link would replace the link."""
    path = Path(os.path.realpath(path)) if Path(path).is_symlink() else Path(path)
    fd, tmp = tempfile.mkstemp(prefix=f".{path.name}.", suffix=".tmp", dir=path.parent)
    try:
        with os.fdopen(fd, "wb") as f:
            f.write(data)
            f.flush()
            try:
                os.fchmod(f.fileno(), stat.S_IMODE(os.stat(path).st_mode))
            except FileNotFoundError:
                pass  # a new file keeps mkstemp's 0600
            os.fsync(f.fileno())
        os.replace(tmp, path)
    except BaseException:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise
    try:
        dir_fd = os.open(path.parent, os.O_RDONLY)
        try:
            os.fsync(dir_fd)  # the rename itself, made durable
        finally:
            os.close(dir_fd)
    except OSError:
        pass  # a filesystem that cannot fsync a directory: the file itself is on disk


def units_bytes(units: dict) -> bytes:
    return (json.dumps(units, indent=2, ensure_ascii=False) + "\n").encode()


def preset_bytes(sensor: str, settings: dict, note: str | None, maker_dump: dict | None = None) -> bytes:
    """The canonical bytes of a preset: sorted keys, compact. Its name is the sha256 of exactly these bytes, so the same settings for the same
    model are one file. `maker_dump` ({sha256, format, name, media_type}) names the maker's own dump of the settings the device ran with (R10); its bytes are
    a file of their own in `dumps/`, named by that sha256, and the preset's hash covers the name."""
    body = {"preset_version": PRESET_VERSION, "sensor": sensor, "settings": settings}
    if note:
        body["note"] = note
    if maker_dump:
        body["maker_dump"] = maker_dump
    return json.dumps(body, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode()


def dump_file_name(dump: dict) -> str:
    """The name of a maker's dump in the presets folder's `dumps/`: its sha256 and a suffix from its media type."""
    return f"{dump['sha256']}.{'json' if dump.get('media_type') == 'application/json' else 'bin'}"


def check_dump_ref(dump) -> None:
    """Raise ValueError unless `dump` is the reference a preset holds to a maker's dump: {sha256, format, name, media_type}, each a string, the hash 64 hex digits."""
    if not (isinstance(dump, dict) and set(dump) == {"sha256", "format", "name", "media_type"} and all(isinstance(v, str) and v for v in dump.values())
            and re.fullmatch(r"[0-9a-f]{64}", dump["sha256"])):
        raise ValueError(f"maker_dump must be {{sha256, format, name, media_type}}, the hash 64 hex digits, not {dump!r}")


def check_preset(sensor, settings, note) -> None:
    """Raise ValueError saying what is wrong. A preset holds names and values only; the reader checks them against the device on apply."""
    if not (isinstance(sensor, str) and sensor):
        raise ValueError("sensor must be a sensor page's id")
    if not (isinstance(settings, dict) and settings):
        raise ValueError("settings must be a non-empty object of name: value")
    for k, v in settings.items():
        if not (isinstance(k, str) and k):
            raise ValueError(f"a setting's name must be a non-empty string, not {k!r}")
        if not (isinstance(v, (bool, str)) or (isinstance(v, (int, float)) and math.isfinite(v))):
            raise ValueError(f"setting {k!r}: {v!r} is not true or false, a number or a word")
    if note is not None and not (isinstance(note, str) and len(note) <= 200):
        raise ValueError("note must be text of at most 200 characters")


def sha256_hex(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()
