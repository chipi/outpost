"""The robot profiles against the sensor pages (RFC-0043 section 3.4, integration step e). A sensor of a robot's profile that names a page (`sensors.<id>.sensor`) holds each value the
page's `settings.navigator` gives equal to the page's, or says why: nothing merges at run time (section 3.4), so agreement is enforced here.

    python3 scripts/check_profile_pages.py [ROOT]        exit 1 on a problem below, each printed as `robots/<robot>/profile.json sensors.<id> (<variant>): ...`

For every robots/*/profile.json, in each variant it has (merged as runfile.profile.merge_variant does; the base when it has none), for each sensor that names a page:
  - the page must be in the shared catalog (ROOT/sensors/<page>/sensor.json) and readable: a private catalog is a machine's, not the repository's, so a profile cannot rest on one;
  - each `settings.navigator.<field>.value` of the page that is not null (null is "not set": nothing to hold equal) must equal the sensor's `<field>`, or the sensor's
    `page_why.<field>` must be a sentence. A field the page does not give is not compared; a field the page gives and the sensor lacks is a disagreement.
`page_why` and not `why`: a sensor block's `why` is already the profile's text for a block with `measured` (profile.META), one sentence for the whole block.
A sensor that names no page is not looked at (inline values stay valid, section 3.4). The Workshop's own check of a page is `make test-workshop`; this reads only what it compares."""

import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "libs" / "runfile" / "src"))
from runfile.profile import FormatError, merge_variant  # noqa: E402

ID = re.compile(r"^[a-z0-9][a-z0-9-]*$")        # a sensor page's id: the Workshop's own rule (sensorpage.ID)
MISSING = object()


def _page(root: Path, sid: str):
    """(navigator settings {field: value}, None) or (None, why not)."""
    if not ID.match(sid):
        return None, f"sensor {sid!r} is not a sensor page's id"
    file = root / "sensors" / sid / "sensor.json"
    if not file.is_file():
        return None, f"sensor {sid!r} has no page in the shared catalog ({file.relative_to(root)} is not there)"
    try:
        page = json.loads(file.read_text())
        settings = ((page.get("settings") or {}).get("navigator") or {}) if isinstance(page, dict) else None
        if settings is None or not all(isinstance(v, dict) for v in settings.values()):
            raise ValueError("not a sensor page with settings.navigator as {field: {value, ...}}")
    except (OSError, ValueError) as exc:
        return None, f"the page of sensor {sid!r} cannot be read: {exc}"
    return {k: v.get("value") for k, v in settings.items() if v.get("value") is not None}, None


def _variants(raw: dict) -> list:
    return sorted(raw.get("variants") or {}) or [None]


def check(root: Path) -> list:
    """The problems of every robots/*/profile.json under `root`, sorted."""
    root, problems, pages = Path(root), [], {}
    for file in sorted(root.glob("robots/*/profile.json")):
        name = file.relative_to(root).as_posix()
        try:
            raw = json.loads(file.read_text())
        except (OSError, ValueError) as exc:
            problems.append(f"{name}: cannot be read: {exc}")
            continue
        reported = set()
        for variant in _variants(raw):
            try:
                merged = merge_variant(raw, variant) if variant else raw
            except FormatError as exc:
                problems.append(f"{name} ({variant}): cannot be merged: {exc}")
                continue
            for key, sensor in sorted((merged.get("sensors") or {}).items()):
                page = sensor.get("sensor") if isinstance(sensor, dict) else None
                if page is None:
                    continue
                where = f"{name} sensors.{key}" + (f" ({variant})" if variant else "")
                if not isinstance(page, str):
                    problems.append(f"{where}: `sensor` is not text")
                    continue
                if page not in pages:
                    pages[page] = _page(root, page)
                settings, why = pages[page]
                if why:
                    if (key, page) not in reported:           # a page that is not there is not there in every variant: said once
                        reported.add((key, page))
                        problems.append(f"{name} sensors.{key}: {why}")
                    continue
                reasons = sensor.get("page_why") if isinstance(sensor.get("page_why"), dict) else {}
                for field, value in sorted(settings.items()):
                    have = sensor.get(field, MISSING)
                    if have != value or isinstance(have, bool) != isinstance(value, bool):
                        said = reasons.get(field)
                        if isinstance(said, str) and said.strip():
                            continue
                        got = "has none" if have is MISSING else f"is {json.dumps(have)}"
                        problems.append(f"{where}: {field} {got}, page {page!r} gives {json.dumps(value)} (settings.navigator.{field}); "
                                        f"make them equal, or give `page_why.{field}` the reason the robot's value differs")
    return problems


def main(argv: list) -> int:
    root = Path(argv[1]) if len(argv) > 1 else Path(__file__).resolve().parents[1]
    problems = check(root)
    for p in problems:
        print(p)
    print(f"check_profile_pages {'FAIL' if problems else 'PASS'} ({len(problems)} problems)")
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
