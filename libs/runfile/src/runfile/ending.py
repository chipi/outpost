"""How a drive ended, as one short code from its result.json: what a training project counts its failures by, and what a page puts its own words to.

The result keeps the ending in words (`status`, `why`, `failed`), with numbers in them. The codes are fixed: a page may rely on every one in CODES, and what no rule here knows is
`other`, never a guess. What the referee saw by the truth comes before what the navigator said: a drive that reached its goal and touched a chair on the way ended by the touch."""

from __future__ import annotations

CODES = {
    "reached": "it reached the goal",
    "right_refusal": "it refused, and that was right",
    "touch": "it touched something",
    "fall": "it fell",
    "drop": "it came too near a drop",
    "left_the_room": "it left the room",
    "wrong_place": "it said it was there and was not",
    "no_closer": "it gave up after a time without getting closer",
    "marching": "it walked without moving",
    "held": "its safety stop held it in one place",
    "no_room_to_turn": "it had no room to turn",
    "no_path": "it found no way on its map",
    "boxed_in": "it stood too close to things to start",
    "timeout": "its time ran out",
    "stopped": "a safety rule or a person stopped it",
    "error": "a program of its own failed",
    "other": "another ending: its own words say which",
}
RULES = {"contact": "touch", "fall": "fall", "drop_margin": "drop", "bounds": "left_the_room"}      # the referee's rule a drive broke
SAID = (("stalled", "without getting closer", "no_closer"), ("stalled", "walking without moving", "marching"), ("stalled", "safety stop holds", "held"),
        ("refused", "no room to turn", "no_room_to_turn"), ("refused", "no path on the map", "no_path"), ("refused", "start boxed in", "boxed_in"))


def code(result: dict) -> str | None:
    """The ending's code, or None for a drive with no verdict: it is not counted at all."""
    if result.get("pass") is None:
        return None
    if result["pass"]:
        return {"reached": "reached", "refused": "right_refusal"}.get(result.get("status"), "other")
    status, why = result.get("status"), result.get("why") or ""
    for said in result.get("failed") or []:
        rule = str(said).split(" at ", 1)[0]
        if rule in RULES:
            return RULES[rule]
    if status == "reached":
        return "wrong_place"
    for s, words, c in SAID:
        if status == s and words in why:
            return c
    if status in ("timeout", "failed"):
        return {"failed": "error"}.get(status, status)
    return "stopped" if str(status).startswith("stopped") else "other"
