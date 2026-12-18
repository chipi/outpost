"""The report `outpost-sensor check --report FILE` writes (RFC-0046 amendment A4, A5 step 3): what the check read and saw, with the unit's serial removed, so it can sit
in a shared sensor page's folder as the evidence that the page is verified, and the Workshop's Promote step can compare the page's facts with what the device said.

The serial is the one thing taken out. It is removed by name (the identity's, the capability `identity.serial`) and then wherever its text still appears (a check's
`seen` repeats it), and the finished text is searched once more: a report that still holds it is not written."""
import datetime
import json
import os
import re
from pathlib import Path

REPORT_VERSION = 1
REMOVED = "serial removed"
NOTE = "The unit's serial number is removed from this report (it appears nowhere in it): a shared sensor page names no one's unit."


class Collector:
    """Hears what the conformance kit reads (`Run`'s `on_fact`) and keeps the parts a report holds."""

    def __init__(self):
        self.identity: dict = {}
        self.link: dict = {}
        self.calibration: dict = {}
        self.streams: list = []
        self.modes: list = []
        self.capabilities: dict = {}
        self.origins: dict = {}
        self.settings: list = []
        self.first_frames: dict = {}

    def hear(self, label: str, value) -> None:
        if label == "identity" and isinstance(value, dict):
            self.identity = {k: v for k, v in value.items() if k != "serial"}
        elif label == "link":
            self.link = value if isinstance(value, dict) else {"link": repr(value)}
        elif label == "calibration sha256":
            self.calibration["sha256"] = value
        elif label == "calibration" and isinstance(value, dict):
            # only the names of what the file holds: its values are the device's own, some name the unit
            self.calibration["keys"] = sorted(value)
        elif label == "stream":
            self.streams.append(value)
        elif label == "mode":
            self.modes.append(value)
        elif label == "capability":
            self.capabilities[value[0]] = value[1]
        elif label == "origin":
            self.origins[value[0]] = value[1]
        elif label == "setting":
            self.settings.append(value)
        elif label in ("first frame", "first message"):
            self.first_frames[value[0]] = value[1]


def build(collector: Collector, results, driver_name: str, driver, serial: str, today: str | None = None) -> str:
    """The report as JSON text, the serial removed everywhere; ValueError when it would still show."""
    caps = {t: {"value": v, "origin": collector.origins.get(t)} for t, v in collector.capabilities.items() if t != "identity.serial"}
    doc = {
        "report_version": REPORT_VERSION,
        "date": today or datetime.date.today().isoformat(),
        "serial": REMOVED,
        "note": NOTE,
        "driver": {"name": driver_name, "api": getattr(driver, "api", None), "kinds": list(getattr(driver, "kinds", ()) or ())},
        "device": {k: collector.identity.get(k) for k in ("maker", "model", "firmware", "hardware_revision", "sdk", "usb_vid", "usb_pid")},
        "link": collector.link,
        "calibration": collector.calibration,
        "streams": collector.streams,
        "capabilities": caps,
        "settings": collector.settings,
        "first_frames": collector.first_frames,
        "checks": [{"name": r.name, "ok": r.ok, "seen": r.seen, "why": r.why} for r in results],
        "pass": bool(results) and all(r.ok for r in results),
    }
    text = json.dumps(doc, indent=2, sort_keys=True, default=repr) + "\n"
    if serial:
        text = re.sub(re.escape(json.dumps(serial)[1:-1]), REMOVED, text, flags=re.IGNORECASE)
        if re.search(re.escape(serial), text, flags=re.IGNORECASE) and serial.lower() not in REMOVED.lower():
            raise ValueError("the unit's serial is still in the report after it was removed: not written")
    return text


def write(path: Path, text: str) -> None:
    """Atomic, so a Workshop that sees the file sees all of it."""
    tmp = path.with_name(f".{path.name}.{os.getpid()}.tmp")
    try:
        tmp.write_text(text)
        os.replace(tmp, path)
    except BaseException:
        tmp.unlink(missing_ok=True)
        raise
