"""The lab's data folder for a probe that reads runs: $OBSERVATORY_DATA, else the installation's `data` (runfile.catalog.default_data, ADR-0043).
A probe that takes the folder as an argument does not need this."""

from pathlib import Path

from runfile.catalog import default_data


def data() -> Path:
    d = default_data()
    if d is None:
        raise SystemExit("no data folder: set OBSERVATORY_DATA, or name `data` in the installation file (~/.config/outpost/installation.json)")
    return d
