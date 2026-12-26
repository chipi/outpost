"""What the rehearsal reads of the lab: the scene, the oak's profile and the kinds, from the lab's own files. Test side only; nothing shipped imports it."""

import copy
import json
from pathlib import Path

from runfile.profile import load_profile

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[3]
ROBOT = REPO / "robots" / "ev3-base-oak"
SCENE_FILE = REPO / "scenes" / "apartment-objects" / "scene.json"
KINDS = ("red_cube", "green_cube", "blue_cube", "yellow_cube")
CUBE_HALF_M = 0.05      # the cubes are 0.1 m on a side: the bound on a perfect model's error that the brief names


def scene() -> dict:
    return json.loads(SCENE_FILE.read_text())


def objects() -> list:
    return scene()["objects"]


def boxes() -> list:
    return scene()["boxes"]


def profile_data(edit=None) -> dict:
    """The merged simulator variant of the oak's profile (what the perception process and the referee's check both read).
    `edit(data)` may change the copy first: a test that wants another camera mount gives it here, for the oracle and for the code under test alike."""
    data = copy.deepcopy(load_profile(ROBOT / "profile.json", "sim").data)
    if edit:
        edit(data)
    return data
