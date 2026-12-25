"""The perception process (RFC-0053 part 3, stage (c)): asks a vision model through the gateway for what a simulated camera sees, converts each answer to detections in the robot's frame at the
capture, and records the calls and the results as its own part of the run. A sibling of the navigator, never its child, and never the navigator's input in stage (c).

It imports runfile and outpost_modelgate only (scripts/check_boundaries.py): not the runner, not the host library, not the truth's modules. Its frames come from the image socket, its numbers from
the profile, its prompts from the profile's vocabulary: the scene file never reaches it.
"""

CONTROL_CONTRACT = 1        # the control seam's: the reader's own commands, so the referee records it with the one client (RFC-0053 Q6)
PROTOCOL = "outpost-perception"
