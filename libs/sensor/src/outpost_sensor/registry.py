"""Drivers are found at run time through the entry-point group `outpost_sensor.drivers`: a package
installed into the reader's environment adds a driver with no change here. The built-in drivers
register the same way."""

from dataclasses import dataclass
from importlib.metadata import entry_points

from outpost_sensor.device import DRIVER_API, KINDS, Device, Driver

GROUP = "outpost_sensor.drivers"


class DriverUnavailable(Exception):
    """No such driver, or it cannot run here; the message says why."""


@dataclass(frozen=True)
class Entry:
    name: str
    status: str  # "ok", "sdk missing", "refused", "broken"
    detail: str = ""
    driver: Driver | None = None

    @property
    def usable(self) -> bool:
        return self.status == "ok"

    def line(self) -> str:
        if self.driver is None:
            return f"{self.name}: {self.status}: {self.detail}"
        text = f"{self.name}: api {self.driver.api}, kinds {','.join(self.driver.kinds)}"
        return text if self.usable else f"{text}, {self.status}: {self.detail}"


def _entry(ep) -> Entry:
    try:
        driver = ep.load()()
    except ImportError as exc:
        return Entry(ep.name, "broken", f"cannot import {ep.value}: {exc}")
    except Exception as exc:
        return Entry(ep.name, "broken", f"cannot build {ep.value}: {exc!r}")
    if not isinstance(driver, Driver):
        return Entry(ep.name, "broken", f"{ep.value} is not an outpost_sensor.device.Driver")
    if driver.api != DRIVER_API:
        return Entry(ep.name, "refused", f"implements driver api {driver.api}, this reader speaks {DRIVER_API}", driver)
    unknown = [k for k in driver.kinds if k not in KINDS]
    if not driver.kinds or unknown:
        return Entry(ep.name, "refused", f"kinds {list(driver.kinds)} must be a non-empty subset of {list(KINDS)}", driver)
    try:
        driver.check()
    except ImportError as exc:
        return Entry(ep.name, "sdk missing", str(exc), driver)
    return Entry(ep.name, "ok", driver=driver)


def discover(eps=None) -> dict[str, Entry]:
    """Every registered driver by name, usable or not. `eps` replaces the installed entry points."""
    found: dict[str, Entry] = {}
    for ep in entry_points(group=GROUP) if eps is None else eps:
        if ep.name in found:
            found[ep.name] = Entry(ep.name, "refused", f"two entry points register {ep.name!r}")
        else:
            found[ep.name] = _entry(ep)
    return found


def load(name: str, eps=None) -> Driver:
    entries = discover(eps)
    entry = entries.get(name)
    if entry is None:
        raise DriverUnavailable(f"no driver {name!r}; registered: {', '.join(sorted(entries)) or 'none'}")
    if not entry.usable:
        raise DriverUnavailable(f"driver {name!r}: {entry.status}: {entry.detail}")
    return entry.driver


def find(name: str, serial: str | None = None, eps=None) -> Device:
    """The first device of the driver, or the one with `serial`, not yet opened."""
    found = load(name, eps).detect()
    if serial is not None:
        found = [d for d in found if d.serial == serial]
    if not found:
        raise DriverUnavailable(f"driver {name!r} found no device" + (f" with serial {serial}" if serial else ""))
    return found[0]
