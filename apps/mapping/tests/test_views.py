"""A `range.view` answer as the line's view (views.py): the points' z, what an answer may carry beside them, the profile's sigma and origin when it carries none, and what is refused by name.
Run: cd apps/mapping && uv run --frozen python tests/test_views.py"""

from outpost_mapping import config
from outpost_mapping.views import ViewRefused, sensor_gap, to_view
from rig import Checks, view_answer

check = Checks("MAPPING VIEWS")
STAND_IN = config.Config(config.Start(0.02, 0.03), 10.0, "lidar", 0.011, (0.05, 0.0, 0.2), "sensors.lidar.noise.range_sd_m", ("sensors.lidar.mount.x_m", "sensors.lidar.mount.y_m", "sensors.lidar.mount.z_m"))
NONE = config.Config(config.Start(0.02, 0.03), 10.0, None, None, None, None, ())


def refused(got, cfg):
    try:
        to_view(got, cfg)
    except ViewRefused as exc:
        return str(exc)
    return None


v = to_view(view_answer(5, [(1.0, 0.5), (2.0, -0.5)]), STAND_IN)
check("a bare answer takes the profile's sigma and origin, its sensor's id, and the height of the origin for each point",
      (v.t_ns, v.sensor, v.sigma_m, v.origin, v.points, v.free) == (5, "lidar", 0.011, (0.05, 0.0, 0.2), [(1.0, 0.5, 0.2), (2.0, -0.5, 0.2)], []), v)
v = to_view(view_answer(7, [(1.0, 0.0, 0.3)], free=[[3.0, 1.0]], origin=[0.1, 0.0, 0.25], sigma_m=0.02, sensor="depth"), NONE)
check("an answer's own sigma_m, origin, sensor and free are used, with no profile sensor at all; a point's own z is kept; a free end gets the origin's height",
      (v.sensor, v.sigma_m, v.origin, v.points, v.free) == ("depth", 0.02, (0.1, 0.0, 0.25), [(1.0, 0.0, 0.3)], [(3.0, 1.0, 0.25)]), v)
for name, bad in (("sigma_m", "wide"), ("sigma_m", float("nan")), ("origin", [0.0, "x", 0.2]), ("origin", [0.0, None, 0.2])):
    try:
        to_view(view_answer(1, **{name: bad}), STAND_IN)
        said = None
    except Exception as exc:                                        # noqa: BLE001 - which one it is, is the check
        said = exc
    check(f"{name} {bad!r} is refused by name, not an error that ends the asking", isinstance(said, ViewRefused) and name in str(said), repr(said))
check("an answer's sigma_m beats the profile's", to_view(view_answer(1, sigma_m=0.05), STAND_IN).sigma_m == 0.05)
check("a view with no points is a view (a blank wall at range)", to_view(view_answer(1, []), STAND_IN).points == [])

got = refused(view_answer(1), NONE)
check("no sigma anywhere is refused by the key", got is not None and "sigma_m" in got and "sensor named with --sensor" in got, got)
got = refused(view_answer(1, sigma_m=0.01), config.Config(config.Start(0.02, 0.03), 10.0, "lidar", 0.011, None, "sensors.lidar.noise.range_sd_m", ("sensors.lidar.mount.x_m", "sensors.lidar.mount.y_m", "sensors.lidar.mount.z_m")))
check("no origin anywhere is refused naming the mount keys", got is not None and "sensors.lidar.mount.z_m" in got, got)
check("a point that is not (x, y) is refused", "points holds" in (refused(view_answer(1, [(1.0,)]), STAND_IN) or ""))
check("a captured_at_ns that is not whole nanoseconds is refused", "captured_at_ns" in (refused({"status": "answer", "captured_at_ns": 1.5, "points": []}, STAND_IN) or ""))
check("an origin that is not three numbers is refused", "origin" in (refused(view_answer(1, origin=[0.0, 0.0]), STAND_IN) or ""))

check("sensor_gap names what a profile lacks for views like this", len(sensor_gap(view_answer(1), NONE)) == 2 and sensor_gap(view_answer(1), STAND_IN) == [], sensor_gap(view_answer(1), NONE))
check("... and nothing when the view carries both", sensor_gap(view_answer(1, sigma_m=0.01, origin=[0, 0, 0.1]), NONE) == [])
check.done()
