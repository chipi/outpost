"""The takeover list: the client names that may take the lease from its holder. nxt-web reads them from a file (`--takeover-names`); the EV3's
gate is given them as `--takeover` flags, so this is not in core.py, which the brick carries."""

from pathlib import Path


def load_names(path: Path | None) -> frozenset:
    """One client name per line, blank lines and # comments skipped; no path, or a missing file: nobody."""
    if path is None:
        return frozenset()
    try:
        text = Path(path).read_text()
    except FileNotFoundError:
        return frozenset()
    names = (line.split("#", 1)[0].strip() for line in text.splitlines())
    return frozenset(n for n in names if n)
