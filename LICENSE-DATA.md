# Licence for the catalog's data

The code in this repository is under the [MIT licence](LICENSE). The **catalog's data** listed
below is under the **Creative Commons Attribution 4.0 International licence (CC BY 4.0)**: you may
share and adapt it for any purpose, including commercially, if you give credit to the
robotics-lab project (<https://github.com/chipi/outpost>), link to the licence, and say what
you changed.

- Summary: <https://creativecommons.org/licenses/by/4.0/>
- Full legal code: <https://creativecommons.org/licenses/by/4.0/legalcode>

Decided by the operator on 2026-12-18 (RFC-0046, amendment of 2026-12-18, A7).

## What is the catalog's data

- Every sensor page: `sensors/<id>/sensor.json` and the files beside it.
- A robot's description: `robots/<robot>/profile.json`, `registration.json` and `robot.json`.
- The synthetic frames, truth and scoring files of `datasets/b2-vision-t1/` (see its README).

## What it is not

- **The model replies in `datasets/b2-vision-t1/`** (`calls.jsonl`, `cache.jsonl`): the outputs of
  Google's and Qwen's models, recorded as returned; the providers' terms apply.
- **The makers' words.** A sensor page quotes its maker's documents verbatim, each quote with its
  source. The quotes stay their authors'; this licence gives no rights to them.
- **Third-party material,** each under its own terms:
  - the Microduck's model, Pollen Robotics': see [`robots/duck/NOTICE.md`](robots/duck/NOTICE.md);
  - the LEGO models from the LDraw library, fetched and not committed: see
    [`robots/ldraw/README.md`](robots/ldraw/README.md);
  - Foxglove's schemas: `libs/runfile/src/runfile/schemas/LICENSE-foxglove-schemas.txt`;
  - the vendored browser libraries: their licences in `libs/web/vendor/npm/`.
- **Code,** including the files that generate data (`from_mjcf.py`, `lighten.py`): MIT.
- **A person's installation** (units and their serials, calibration files, recordings, presets):
  never in this repository.
