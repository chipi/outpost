# Bring your own sensor

**Status: provisional.** Written on 2026-12-16 against main at `03c4711a`, from the folders' own
READMEs and contracts (linked, not copied). The commands were not run for this page, and nothing
here has run on a real camera: the `oak` and `realsense` drivers are written from their SDKs'
documents. The design is [RFC-0046](../rfc/RFC-0046-bring-your-own-sensor.md); the reader is
[ADR-0042](../adr/ADR-0042-one-sensor-viewer.md).

## What you can bring

A sensor reaches the Workshop through three separate pieces, and only the middle one is code.

| Piece | What it is | Where it lives | Rebuild? |
| --- | --- | --- | --- |
| A model | a sensor page: facts, each with a source, a quote and a date | `sensors/<id>/sensor.json` | no |
| A driver | how a family of devices is read: identity, link, calibration, streams, settings | `libs/sensor`, registered as a plug-in | no, if the sensor is of a kind the lab has |
| A unit | one physical sensor: label, serial, where it is | the Workshop's units file, per machine | no |

A kind (depth image, image, detections) is the one thing that needs the lab to change: a new kind
of data is decided in an RFC. The kinds the reader can publish today are `depth_image`, `image` and
`detections`.

## 1. A sensor page

Add `sensors/<id>/sensor.json`, where the folder's name is the page's `id`. Every fact carries a
source URL, a verbatim quote, the date it was read and whether the source is the maker's. A page
that names its `driver` and a `match` (the product string the driver reports, and optionally a USB
vendor and product id) is recognised when that device is plugged in. The format, field by field, is
in [`sensors/README.md`](https://github.com/chipi/robotics-lab/blob/main/sensors/README.md) and
[RFC-0043](../rfc/RFC-0043-sensor-profiles-and-units.md) section 3.2; the two pages that exist,
`sensors/oak` and `sensors/d435`, are the examples.

The page is checked in Python when the Workshop reads it, and by `make test-workshop`. **There is no
JSON Schema file for it yet**, so nothing outside the repository can check a page before the Workshop
does.

## 2. A driver

A driver is a class in this repository, registered under the entry-point group
`outpost_sensor.drivers` in `libs/sensor/pyproject.toml`, and accepted when it passes the
conformance kit. The interface, the kit and the rules (a value is declared only when the device says
it or the maker's document does, with its origin and, for a document, a verbatim quote; a stream
has its modes, a setting its bounds; the registry loads only this repository's own) are in
[`libs/sensor/CONTRACT.md`](https://github.com/chipi/robotics-lab/blob/main/libs/sensor/CONTRACT.md),
"Drivers" and "Capabilities and settings". To try one on the desk, from `libs/sensor`:

```sh
uv sync --frozen                         # add --extra oak or --extra realsense for a maker's SDK
uv run outpost-sensor drivers            # is it registered, and does its SDK import
uv run outpost-sensor list               # is the device found
uv run outpost-sensor check --device NAME   # the kit against the real device, no reader running
```

`check` prints every value it reads and each check as PASS or FAIL with what it saw. The flags of
each command are in [the command line guide](command-line.md#8-the-sensor-reader-and-the-workshop).

The capability vocabulary a driver declares from is a data file, not Python code:
[`vocabulary.json`](https://github.com/chipi/robotics-lab/blob/main/libs/sensor/src/outpost_sensor/vocabulary.json),
`vocabulary_version` 1, with its JSON Schema (draft 2020-12), `vocabulary.schema.json`, beside it.
A driver written in another language, such as a Swift app for a phone, reads that file and does not
copy it by hand. It lists each term's name, type, unit, allowed values and meaning, for the common
block and for each kind. The raw path, for a program that fetches it:

<https://raw.githubusercontent.com/chipi/robotics-lab/main/libs/sensor/src/outpost_sensor/vocabulary.json>

A driver from outside the repository is meant to be a separate program that speaks the reader's
two faces. **Its wire-level kit is not built**, so today only a driver inside the repository can be
accepted.

## 3. A unit

Start a reader with the camera plugged in, start the Workshop with `--installation` naming it, and open
Discover ("plug it in"). The Workshop offers one of four things for each device it sees: the unit is
known, a new unit of a model the catalog has, a model with no page (it lists the steps of section 1;
no agent drafts the page), or nothing found. Accepting is the operator's own act; it appends the
unit to the units file and writes nothing else. The commands are in
[`apps/workshop/README.md`](https://github.com/chipi/robotics-lab/blob/main/apps/workshop/README.md).

## What this page does not cover

- A schema file for the page or the units file, and a worked example on this site: neither is
  built (tracked as C7 and D14 in
  [the review's findings](../wip/WORKSHOP-REVIEW-FINDINGS.md)).
- Sensors the gate reads (the LEGO sensors) and the duck's own: they keep their paths.
- Benches, simulator adapters and proposals to change a sensor page: not built.
