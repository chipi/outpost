"""The navigator's camera socket, seam 7: its version and one check that a face answers it (VIEWER-PLATFORM-PLAN section 7, step 4, item 2).

`check_face(call)` takes the face's `call(method, params) -> result` (the result object of its JSON-RPC answer) and returns the problems it found, empty
when the face conforms. The simulated face (`outpost_runner.camera`) and the real one (`outpost_sensor.face`) are held to it, so there is one definition
of what the navigator reads, not two.

Standard library only and importing nothing of the repository's: the sensor reader keeps a byte-equal copy (`outpost_sensor/cameracontract.py`, held
equal by `libs/sensor/tests/test_cameracontract_copy.py`), as the Workshop does `catalogstatus`.
"""

CAMERA_CONTRACT = 2  # 2 since the image socket (RFC-0053 4.3, 4.6): the camera socket answers hello, camera.info, camera.detect; the image socket hello and camera.image
INFO_KEYS = ("hfov_deg", "range_m", "period_s")
DETECTION_KEYS = ("kind", "x", "y", "radius", "z0", "z1", "range_m", "confidence", "source")


def _number(v) -> bool:
    return isinstance(v, (int, float)) and not isinstance(v, bool)  # bool is an int in Python, and not a number here


def _text(v) -> bool:
    return isinstance(v, str) and bool(v)


def _check_hello(result) -> list[str]:
    if not isinstance(result, dict):
        return [f"hello: the result is {result!r}, not an object"]
    out = []
    if result.get("contract") != CAMERA_CONTRACT:
        out.append(f"hello: contract is {result.get('contract')!r}, the navigator reads {CAMERA_CONTRACT}")
    if not isinstance(result.get("name"), str):
        out.append(f"hello: name is {result.get('name')!r}, not a string")
    return out


def _check_info(result) -> list[str]:
    if not isinstance(result, dict):
        return [f"camera.info: the result is {result!r}, not an object"]
    out = []
    if set(result) != set(INFO_KEYS):
        out.append(f"camera.info: keys are {sorted(result)}, must be exactly {sorted(INFO_KEYS)}")
    for k in INFO_KEYS:
        if k in result and not (_number(result[k]) and result[k] > 0):
            out.append(f"camera.info: {k} is {result[k]!r}, not a number above 0")
    return out


def _check_detection(i: int, d) -> list[str]:
    where = f"camera.detect: detections[{i}]"
    if not isinstance(d, dict):
        return [f"{where} is {d!r}, not an object"]
    out = []
    if set(d) != set(DETECTION_KEYS):
        out.append(f"{where}: keys are {sorted(d)}, must be exactly {sorted(DETECTION_KEYS)}")
    for k in ("kind", "source"):
        if k in d and not _text(d[k]):
            out.append(f"{where}: {k} is {d[k]!r}, not a non-empty string")
    bad = [k for k in DETECTION_KEYS if k not in ("kind", "source") and k in d and not _number(d[k])]
    out += [f"{where}: {k} is {d[k]!r}, not a number" for k in bad]
    if bad:
        return out
    if "confidence" in d and not 0 <= d["confidence"] <= 1:
        out.append(f"{where}: confidence {d['confidence']!r} is outside 0 to 1")
    if "radius" in d and d["radius"] < 0:
        out.append(f"{where}: radius {d['radius']!r} is below 0")
    if "range_m" in d and d["range_m"] < 0:
        out.append(f"{where}: range_m {d['range_m']!r} is below 0")
    if "z0" in d and "z1" in d and d["z0"] > d["z1"]:
        out.append(f"{where}: z0 {d['z0']!r} is above z1 {d['z1']!r}")
    return out


def _check_detect(result) -> list[str]:
    if not isinstance(result, dict):
        return [f"camera.detect: the result is {result!r}, not an object"]
    out = []
    if set(result) != {"wall_ns", "detections"}:
        out.append(f"camera.detect: keys are {sorted(result)}, must be exactly ['detections', 'wall_ns']")
    if "wall_ns" in result and not (isinstance(result["wall_ns"], int) and not isinstance(result["wall_ns"], bool)):
        out.append(f"camera.detect: wall_ns is {result['wall_ns']!r}, not an integer")
    found = result.get("detections")
    if "detections" in result and not isinstance(found, list):
        out.append(f"camera.detect: detections is {found!r}, not a list")
    elif isinstance(found, list):
        for i, d in enumerate(found):
            out += _check_detection(i, d)
    return out


def check_face(call) -> list[str]:
    """The problems found in a face's answers to hello, camera.info and camera.detect; empty when it conforms. A call that raises is a problem, not a crash."""
    out = []
    for method, check in (("hello", _check_hello), ("camera.info", _check_info), ("camera.detect", _check_detect)):
        try:
            result = call(method, {})
        except Exception as e:
            out.append(f"{method}: the call raised {type(e).__name__}: {e}")
            continue
        out += check(result)
    return out
