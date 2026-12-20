"""The room the scan tests share, as ranges by REP-103 bearing, in pure Python: serve_scan_stub.py publishes it as a LaserScan, test_viewer_scan_page.py counts and draws it
(the Observatory's venv has no numpy, so nothing here imports any), and fake_c1.py has the fake C1 send it as nodes. TEST DATA."""

import math


class Scene:
    """The room, as ranges by REP-103 bearing: a round wall at 2 m, and four marks at the sensor's front, left, rear and right."""

    WALL = 2.0
    LEFT_BLOCK = 0.8  # +y, bearing +90 degrees
    TOO_NEAR = 0.03  # at the front: nearer than the 0.05 m blind range
    TOO_FAR = 13.0  # at the right, bearing -90 degrees: beyond the 12 m maximum
    # the rear (bearing 180 degrees) is a reading with no distance, 0

    def range_at(self, bearing: float) -> float:
        deg = math.degrees((bearing + math.pi) % (2 * math.pi) - math.pi)
        if abs(deg - 90) < 4:
            return self.LEFT_BLOCK
        if abs(deg) < 2:
            return self.TOO_NEAR
        if abs(deg + 90) < 4:
            return self.TOO_FAR
        if abs(abs(deg) - 180) < 2:
            return 0.0
        return self.WALL
