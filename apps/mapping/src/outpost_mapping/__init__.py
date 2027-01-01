"""The mapping process (RFC-0069 step 4): runs one slam mapper beside a robot's navigator. It reads the robot's odometry and asks its view socket for views of distances, passes both to the mapper on the line
(`slam.line`), and answers the navigator on a socket of its own where the robot is and what the map looks like.

It imports runfile and slam only (scripts/check_boundaries.py): no navigator, no robot, no simulator. The navigator's side of the socket is navcore's `own_map@1`, which imports none of this: only the socket joins them.
"""

PROTOCOL = "outpost-mapping"
CONTRACT = 1        # the socket's: hello, map.status, map.grid
