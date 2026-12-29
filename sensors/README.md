# sensors

One folder per sensor model: `sensors/<id>/sensor.json`, the sensor page of
[RFC-0043](../docs/rfc/RFC-0043-sensor-profiles-and-units.md) section 3.2 (documents, facts with
their sources, pictures, the kinds it provides, simulator models, settings). The folder is the
catalog: nothing else lists the sensors. A sensor is added or removed by a reviewed change that adds
or deletes its folder, as sensors arrive or leave the lab; the folder's name is the page's `id`
(`outpost_workshop.sensorpage.catalog` refuses a page whose id differs). A unit (a physical sensor,
with its serial and its place) is not here: the units file lives in the Workshop's state folder, per
machine, and names a page by its id, so a unit whose page was removed fails validation.

Every fact on a page carries a source URL, a verbatim quote, the date it was read and whether the
source is the maker's. A number measured on one of the operator's own units is unit data, not a fact
of the page.

A page may also name its `driver` (a driver id: `realsense`, `oak`, `rplidar`) and a `match`
([RFC-0046](../docs/rfc/RFC-0046-bring-your-own-sensor.md) section 3.4): `model`, the product string
the driver reports (an exact string or a pattern), and optionally `usb` with a `vid` and a `pid`, four
hexadecimal digits each. A `match` needs a `driver`. `d435` gives only its `pid` (`0B07`, from the
cameras' notes): the Intel vendor id is in none of the repository's documents, so it is left out.
`lidar` names its driver and gives `model` as `RPLIDAR model 0x4?`: the driver reports the model
byte as the device says it, and Slamtec's SDK names a high nibble of 4 the C series (`case 4: //C
series`, `sl_lidar_driver.cpp`); no line read gives the C1's own byte (Slamtec's protocol PDF
answered 403). The pattern is therefore the C series, a choice that a first C1 settles (the pattern
then becomes its byte). It gives no `usb`: the ids `10C4:EA60` are Slamtec's udev rule for its
RPLIDAR adapter, which the driver uses to find candidate ports, and not a statement about the C1.

## What a camera's pictures let a model recognise

`benches/recognition/<name>/` holds a recognition set: `result.json` (what two models found and
missed) and its small pictures, shown on the sensor's page. `scripts/experiments/turntable.py page`
writes it from a set of pictures both models were asked about; it is not edited by hand. The sets
so far are of drawn things in the simulator, and the page says so.

## A private catalog

This folder is the **shared** catalog: the repository is public, so everything here is shared. Pages
you want to keep to yourself go in a **private catalog**, a folder with the same layout
(`<folder>/sensors/<id>/sensor.json`) that the Workshop reads beside this one and marks `private`
([RFC-0046](../docs/rfc/RFC-0046-bring-your-own-sensor.md) amendment A2 and A3).

- **Where.** By default `~/Documents/Outpost/catalog` on macOS, `<your documents folder>/Outpost/catalog`
  on Linux (`xdg-user-dir DOCUMENTS`, else `$XDG_DOCUMENTS_DIR`, else `~/Documents`) and
  `%USERPROFILE%\Documents\Outpost\catalog` on Windows. The Workshop makes that folder, with an
  empty `sensors/` and a README, when it starts; the Sensors page shows the path in use. To keep it
  elsewhere, set `catalog` in the Workshop's installation file or start it with `--catalog DIR`; a
  folder you set that is not there is reported, never made.
- **As a private git repository.** Make the repository private on your host, clone it where you want
  the catalog (`git clone git@host:you/my-sensors.git ~/Documents/Outpost/catalog`, or any folder you
  then name as `catalog`), keep the pages under `sensors/` in it, and commit and push them as you
  would any repository. The Workshop only reads the folder; it never runs git. Do not clone it
  inside this repository.
- **Other people's catalogs.** Add a folder (a clone of their published catalog) to the installation's
  `catalogs` list; it is read-only and its models are marked `other:<folder>`.
- **One id, one model.** The same `id` in two catalogs is refused with both files named; neither is
  listed until one is renamed or removed. To publish a private page, move its folder here in one
  reviewed commit.

`catalog` and `catalogs` are keys of `runfile`'s installation file, the lab's one (built 2026-12-21).

## Status: draft, verified, retired

Every page has a `status` ([RFC-0046](../docs/rfc/RFC-0046-bring-your-own-sensor.md), amendment A4):

- **draft:** written from the maker's documents, every fact with its source and quote. No unit of the
  model has been run through `outpost-sensor check`, so nothing on the page is known to work. The
  Workshop shows it as a draft (the "unknown" badge, never "ok") beside the model, everywhere.
- **verified:** a unit passed `outpost-sensor check` and a first session, and the page's facts were
  compared with what the device reports. The page then carries `"verified": {"at", "by", "check"}`,
  where `check` is a file in the page's own folder holding the check's output **with the unit's
  serial removed** (a shared page names no one's unit). The Workshop refuses a verified page whose
  `check` file is missing; it cannot tell whether the serial is really gone, so the reviewer of the
  promoting commit reads the file.
- **retired:** no longer made or used; kept so old runs still resolve.

A fact may carry `"term"` (a name from `libs/sensor`'s vocabulary, in the common block or a kind the
page provides) and `"tolerance"`: they let Promote compare the fact with what the device reports (below).
The term's type and unit must fit the fact, except that a number may name a term that is a list
with a value for each mode (`scan.range_max_m`): it agrees when every mode's value does. A fact with
no term is one the device cannot confirm (the lidar's `ranging_method` says `DTOF`, the
vocabulary's `scan.method` says `time_of_flight`: the words differ, so it names no term).

`verified` belongs to a verified page and to no other. A kind's maturity (the Workshop's Sensors
page) is the kind table's own and reads no page, so a draft never raises it.

## The pages now

Every page below is a **draft**: none has been checked on hardware through `outpost-sensor check`.

| id | Sensor | Provides | Facts' sources |
| --- | --- | --- | --- |
| `oak` | Luxonis OAK-D Lite (OAK-D-LITE-AF) | depth_image, image, detections | Luxonis |
| `d435` | RealSense D435f | depth_image, image | RealSense (realsenseai.com) |
| `iphone15pro` | Apple iPhone 15 Pro: LiDAR depth, cameras, IMU (driver `iphone`, read at an address, not run on a phone); the research's `iphone` | depth_image, image, imu | Apple |
| `nxt-us` | LEGO MINDSTORMS NXT Ultrasonic Sensor | range | LEGO's archived product page (9846) |
| `nxt-light` | LEGO MINDSTORMS NXT Light Sensor | colour | LEGO's archived product page (9844) and the archived NXT Hardware Developer Kit |
| `nxt-touch` | LEGO MINDSTORMS NXT Touch Sensor | touch | LEGO's archived product page (9843) |
| `nxt-col` | LEGO MINDSTORMS NXT Color Sensor | colour | LEGO's archived product page (10286) |
| `ev3-us` | LEGO MINDSTORMS EV3 Ultrasonic Sensor | range | LEGO's EV3 Hardware Developer Kit and EV3 help |
| `ev3-gyro` | LEGO MINDSTORMS EV3 Gyro Sensor | gyro | the same |
| `ev3-col` | LEGO MINDSTORMS EV3 Color Sensor | colour | the same, and the EV3 help pages for the colour sensor and the raw value |
| `ev3-touch` | LEGO MINDSTORMS EV3 Touch Sensor | touch | the same |
| `ev3-ir` | LEGO MINDSTORMS EV3 Infrared Sensor | range (proximity) | the same |
| `tof` | STMicroelectronics VL53L8CX 8x8 time-of-flight sensor (the chip, not the breakout board) | tof8x8 | ST's datasheet |
| `imu` | CEVA BNO085 inertial measurement unit (the chip, not a board) | imu | CEVA's datasheet |
| `lidar` | SLAMTEC RPLIDAR C1 | scan2d | SLAMTEC's product page |

The 2026-12-09 research (RFC-0042) listed sixteen sensors, on hand or ordered: nxt-us, nxt-light,
nxt-sound, nxt-touch, nxt-col, ev3-us, ev3-gyro, ev3-col, ev3-touch, ev3-ir, oak, d435, iphone, tof,
imu, lidar. Fifteen have a page. **`nxt-sound` has none:** the kind table has no sound kind, and a
page must provide a kind in it (RFC-0046 section 3.4a leaves sound's vocabulary until a first
device is in hand); adding a kind is a decision for the kind table, not for a page.

## Pictures and credit

A page's `pictures` hold the maker's own product images, kept small (at most 320 px, WebP) in the
page's folder and shown by the Workshop (the tiles and rows of My devices, served by
`/api/v1/sensors/{id}/pictures/{name}`). The copyright stays with the manufacturer, so each picture
says whose it is and where it came from:

```json
{"view": "front", "file": "oak-front.webp",
 "from": "https://docs.luxonis.com/...", "source": "https://shop.luxonis.com/.../f_beb6.png",
 "credit": "© Luxonis; the manufacturer holds the copyright", "read_at": "2026-12-21"}
```

`from` is the page it was seen on and `source` the image's own address (both `https`), `credit`
names the holder, `read_at` is the day; `dims_mm` is optional. `file` is one plain name ending in
`.png`, `.jpg` or `.webp`, and must be a file of the folder. A picture whose original address you
do not know is not added, and neither is one of a third party's product (a breakout board is not
the chip a page describes: the `imu` page has none for that reason). The EV3 pictures and those of
`nxt-col` and `nxt-us` are Brickset's copies of LEGO's set photos, credited to LEGO.

## Adding a draft

1. Make `sensors/<id>/sensor.json` (the id is the folder's name) with `"status": "draft"`, no
   `verified`, and a `driver` only if one exists.
2. Put in `documents` the maker's page you read (an archived copy of the maker's page counts as the
   maker's own words, with `archive` true and the archive's URL).
3. Put in `facts` only what you read: the value, its unit, the page's URL as `source`, the **quote
   copied from the page** (search the fetched text for the exact string before writing it) and
   `read_at` the day you read it; `official` is true only for the maker's own site (a retailer's or
   a forum's page is not). A fact the maker does not give is left out, and a page may have none.
4. The Workshop lists the page as soon as the folder is there; `make test-workshop` validates every
   page in this folder.

## Promoting a draft

After a first session, run `outpost-sensor check --device DRIVER --report FILE` on the unit: the
report is the check's output with the unit's serial removed. In the Workshop, open the sensor page
(a draft in the shared or your private catalog), give the report's path, read the comparison (each fact
that names a `term` agrees, differs or is not reported by the device; the others cannot be checked by
it) and press Promote with your name. The Workshop writes `check-<date>.json` and the page's
`status: "verified"` and `verified: {at, by, check}` into the page's folder and tells you to commit;
it runs no git. A fact the device contradicts is never edited for you: correct it with evidence, or
promote with the difference accepted and it is listed in `verified.differences`. A page of someone
else's catalog is read-only. By hand the same two edits are the way to promote, in one reviewed commit.
