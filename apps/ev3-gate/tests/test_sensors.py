"""The EV3 gate's `sensors` in robot.state (ADR-0042's amendment of 2026-12-23): the NXT gate's shape, `{port: {kind, value, ...}}`, for the
ultrasonic, the colour sensor, the infrared sensor and the touch sensor, from the fake hardware and from a folder laid out as ev3dev's sysfs
(docs.ev3dev.org "Sensors"; the file names are the documentation's, not read on a brick). Run: make test-gate ROBOT=ev3-base"""

import tempfile
import time
from pathlib import Path

from ev3test import Brick, check, ev3_gate, finish

def settled(wire, cond, seconds=3.0):
    """The state once cond(state) holds: the gate samples its hardware on its own tick, so a `fake.set` shows a moment later."""
    end = time.monotonic() + seconds
    while True:
        st = wire.call("robot.state")
        if cond(st) or time.monotonic() > end:
            return st
        time.sleep(0.02)


# --- the fake brick, over the socket ----------------------------------------------------------------------------------------------
brick = Brick()
try:
    w = brick.wire("reader")
    st = w.call("robot.state")
    check("the fake's ultrasonic is on port 4 and reads nothing in range", st["sensors"] == {"4": {"kind": "ultrasonic", "unit": "cm", "value": None}}, st.get("sensors"))
    w.call("fake.set", {"range_cm": 80})
    st = settled(w, lambda s: s["sensors"]["4"]["value"] == 80.0)
    check("a range is the ultrasonic's value, in centimetres", st["sensors"]["4"]["value"] == 80.0, st["sensors"])
    w.call("fake.set", {"sensors": {"1": {"kind": "touch", "value": 1}, "2": {"kind": "color", "mode": "COL-REFLECT", "value": 42},
                                    "3": {"kind": "infrared", "mode": "IR-PROX", "value": 37}}})
    got = settled(w, lambda s: "1" in s["sensors"])["sensors"]
    check("the colour, infrared and touch sensors a test sets are in the state, with their ports",
          got["1"] == {"kind": "touch", "value": 1} and got["2"] == {"kind": "color", "mode": "COL-REFLECT", "value": 42}
          and got["3"] == {"kind": "infrared", "mode": "IR-PROX", "value": 37} and got["4"]["value"] == 80.0, got)
    check("reading them takes no lease", w.call("gate.who")["holder"] is None)
finally:
    brick.stop()

# --- ev3dev's sysfs ---------------------------------------------------------------------------------------------------------------
root = Path(tempfile.mkdtemp(prefix="ev3sens-"))


def put(folder, **files):
    folder.mkdir(parents=True, exist_ok=True)
    for name, value in files.items():
        (folder / name).write_text(str(value))


put(root / "tacho-motor" / "motor0", address="outB", position=0, speed=0, count_per_rot=360)
put(root / "tacho-motor" / "motor1", address="outC", position=0, speed=0, count_per_rot=360)
put(root / "power_supply" / "lego-ev3-battery", voltage_now=7400000)
put(root / "lego-sensor" / "sensor0", driver_name="lego-ev3-us", address="ev3-ports:in4", mode="", decimals=1, value0=1234)
put(root / "lego-sensor" / "sensor1", driver_name="lego-ev3-color", address="ev3-ports:in2", mode="COL-COLOR", decimals=0, value0=57)
put(root / "lego-sensor" / "sensor2", driver_name="lego-ev3-touch", address="ev3-ports:in1", mode="", decimals=0, value0=1)
put(root / "lego-sensor" / "sensor3", driver_name="lego-ev3-ir", address="ev3-ports:in3", mode="IR-SEEK", decimals=0, value0=64)

hw = ev3_gate.Ev3devHardware(root=str(root))
reading = hw.read()
sensors = reading["sensors"]
check("each sensor is on the port its address names: touch 1, colour 2, infrared 3, ultrasonic 4", sorted(sensors) == ["1", "2", "3", "4"], sorted(sensors))
check("the ultrasonic is in centimetres, the decimals applied", sensors["4"] == {"kind": "ultrasonic", "unit": "cm", "value": 123.4}, sensors["4"])
check("the colour sensor is reported in the mode it is in (read from its `mode` file, never set by the gate)", sensors["2"] == {"kind": "color", "mode": "COL-COLOR", "value": 57.0}, sensors["2"])
check("the infrared sensor is reported in the mode it is in (IR-SEEK here: beside an ultrasonic the gate does not put it in IR-PROX, as before)", sensors["3"] == {"kind": "infrared", "mode": "IR-SEEK", "value": 64.0}, sensors["3"])
check("the touch sensor is 1 pressed and 0 not", sensors["1"] == {"kind": "touch", "value": 1}, sensors["1"])
modes = {n: (root / "lego-sensor" / n / "mode").read_text() for n in ("sensor0", "sensor1", "sensor2", "sensor3")}
check("the gate wrote no mode but the ultrasonic's, as before: the colour sensor and the infrared sensor (beside an ultrasonic) keep theirs, the touch sensor has none",
      modes == {"sensor0": "US-DIST-CM", "sensor1": "COL-COLOR", "sensor2": "", "sensor3": "IR-SEEK"}, modes)
check("the range the gate has always given is unchanged: the ultrasonic's, 123.4 cm", reading["range_cm"] == 123.4 and reading["has_range"] is True, reading["range_cm"])
put(root / "lego-sensor" / "sensor0", value0=2550)
check("an ultrasonic at 255 cm reads nothing in range, as the range does", hw.read()["sensors"]["4"]["value"] is None, hw.read()["sensors"]["4"])

# the old startup writes, and no new ones: an infrared sensor alone is put in IR-PROX (the elif it was), beside an ultrasonic it is not; a colour sensor is never written
alone = Path(tempfile.mkdtemp(prefix="ev3sens-ir-"))
put(alone / "tacho-motor" / "motor0", address="outB", position=0, speed=0, count_per_rot=360)
put(alone / "tacho-motor" / "motor1", address="outC", position=0, speed=0, count_per_rot=360)
put(alone / "power_supply" / "lego-ev3-battery", voltage_now=7400000)
put(alone / "lego-sensor" / "sensor0", driver_name="lego-ev3-ir", address="ev3-ports:in3", mode="IR-SEEK", decimals=0, value0=10)
put(alone / "lego-sensor" / "sensor1", driver_name="lego-ev3-color", address="ev3-ports:in2", mode="COL-AMBIENT", decimals=0, value0=5)
ev3_gate.Ev3devHardware(root=str(alone))
check("an infrared sensor with no ultrasonic is put in IR-PROX, as it always was", (alone / "lego-sensor" / "sensor0" / "mode").read_text() == "IR-PROX")
check("a colour sensor's mode is left as it is", (alone / "lego-sensor" / "sensor1" / "mode").read_text() == "COL-AMBIENT")
finish("test_sensors")
