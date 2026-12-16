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

A page may also name its `driver` (a driver id: `realsense`, `oak`) and a `match`
([RFC-0046](../docs/rfc/RFC-0046-bring-your-own-sensor.md) section 3.4): `model`, the product string
the driver reports (an exact string or a pattern), and optionally `usb` with a `vid` and a `pid`, four
hexadecimal digits each. A `match` needs a `driver`. `d435` gives only its `pid` (`0B07`, from the
cameras' notes): the Intel vendor id is in none of the repository's documents, so it is left out.

## The pages now

| id | Sensor |
| --- | --- |
| `oak` | Luxonis OAK-D Lite (OAK-D-LITE-AF) |
| `d435` | RealSense D435f |
| `iphone15pro` | Apple iPhone 15 Pro: LiDAR depth, cameras, IMU (no driver yet) |

## History

The 2026-12-09 research (RFC-0042) listed sixteen sensors, on hand or ordered: nxt-us, nxt-light,
nxt-sound, nxt-touch, nxt-col, ev3-us, ev3-gyro, ev3-col, ev3-touch, ev3-ir, oak, d435, iphone, tof,
imu, lidar. That list is history, not a catalog: nothing reads it, and only the two cameras have
pages. A sensor gets a page when it is on the bench.
