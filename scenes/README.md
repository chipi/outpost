# Scenes

Simulated worlds. A drive names one, and the robot starts at the scene's `starts` unless the drive
gives a place. The navigator never reads these files (ADR-0022).

| Scene | What it is for |
| --- | --- |
| `apartment` | Pollen's home: six rooms, furniture, an open stairwell. Most drives are here |
| `apartment-objects` | the same home with things to find |
| `open-floor` | an empty 12 m square |
| `unmapped` | no layout: for runs recorded without one |
| `family-flat` | 9 by 7 m, six rooms, toys on the floor |
| `slanted-house` | no two outer walls parallel or square, a stairwell in the bedroom |
| `two-storey-house` | stairs up and a floor above part of the rooms |

## The homes a robot maps without being given a map

`apartment`, `family-flat`, `slanted-house` and `two-storey-house` are the set on which ways of
mapping are compared: the depth camera alone, and later a lidar. Each way drives the same homes from
the same starts, 15 minutes at most, and is read by the same measures.

| Measure | Limit |
| --- | --- |
| The tour ends by itself | yes |
| Each room's reachable floor on the map | 90 % or more |
| Farthest from where it believes it is | 20 cm |
| 95 % of the drawn walls within | 15 cm |
| Touches anything | no |
| Its middle from a hole | 11 cm or more |

The depth camera alone, 2027-01-01, the camera robot (`ev3-base-oak`), one drive a row:

| Home | Commit | Farthest off | Walls | Minutes | Result |
| --- | --- | --- | --- | --- | --- |
| `apartment` | 316c9419 | 13.5 cm | 8.1 cm | 8.5 | pass |
| `apartment` | 316c9419 | 8.1 cm | 5.5 cm | 9.9 | pass |
| `apartment`, gyro 0.12 % off | 316c9419 | 14.6 cm | 7.0 cm | 8.8 | pass |
| `family-flat` | be136751 | 14.1 cm | 7.1 cm | 9.1 | pass |
| `slanted-house` | be136751 | 17.3 cm | 9.2 cm | 5.7 | pass |
| `two-storey-house` | be136751 | 8.9 cm | 5.7 cm | 3.7 | pass |

The simulated camera measures distance without error; a real one does not. The last three homes were
driven on the version before the final one.

`family-flat`, `slanted-house` and `two-storey-house` are built from their `world.json` by
`outpost-world` (`libs/worlds`); `plan.svg` is the floor plan. The stairwell of `slanted-house` is the
exception: a recipe cannot hold a hole in the floor, so it was added to `scene.json` by hand.
Building that home again loses it, and its floor plan does not show it.
