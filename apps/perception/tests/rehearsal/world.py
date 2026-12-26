"""What the rehearsal reads of the lab: the scene, the oak's profile and the kinds. Test side only; nothing shipped imports it.

The lab is changing the oak's profile, the scene and the check to D3's four kinds (RFC-0058: red_cube, green_cube, blue_cube, yellow_cube, no plain `cube`). Until they land the rehearsal reads
copies of the two things that change, in `fixtures/`: the scene with the kinds set, and the vocabulary block laid over the real profile's merged simulator variant (the rest of the profile, the
camera's mount above all, is the real file's). To read the lab's own files once they carry the kinds, set USE_REAL_FILES to True: that one line is the whole switch.
"""

import copy
import json
from pathlib import Path

from runfile.profile import load_profile

USE_REAL_FILES = False

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[3]
ROBOT = REPO / "robots" / "ev3-base-oak"
SCENE_FILE = REPO / "scenes" / "apartment-objects" / "scene.json" if USE_REAL_FILES else HERE / "fixtures" / "apartment-objects.scene.json"
KINDS = ("red_cube", "green_cube", "blue_cube", "yellow_cube")
CUBE_HALF_M = 0.05      # the cubes are 0.1 m on a side: the bound on a perfect model's error that the brief names


def scene() -> dict:
    return json.loads(SCENE_FILE.read_text())


def objects() -> list:
    return scene()["objects"]


def boxes() -> list:
    return scene()["boxes"]


def profile_data(edit=None) -> dict:
    """The merged simulator variant of the oak's profile (what the perception process and the referee's check both read), with the D3 vocabulary laid over it unless the real files carry it.
    `edit(data)` may change the copy first: a test that wants another camera mount gives it here, for the oracle and for the code under test alike."""
    data = copy.deepcopy(load_profile(ROBOT / "profile.json", "sim").data)
    if not USE_REAL_FILES:
        data["sensors"]["perception"]["vocabulary"] = json.loads((HERE / "fixtures" / "vocabulary.json").read_text())["vocabulary"]
    if edit:
        edit(data)
    return data
