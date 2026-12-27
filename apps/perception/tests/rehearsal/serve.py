"""The image-reading oracle served on loopback in place of the fixed fake gateway of scripts/slow_loop_c9.py: `slow_loop_c9.py fake-gateway DIR` calls `serve(DIR, variant)` unless given `--fixed`.

It is the gateway library's fake provider on 127.0.0.1 whose answers are `blob.BlobOracle`'s: it reads each frame the perception process sends and names the cubes it shows, in yx1000, as robot-er2 does.
Writes DIR/fake-gateway.url when it is up and, on SIGTERM, DIR/fake-gateway.requests (the count) and DIR/oracle-answers.json (per request, the cubes named and their pixels). No paid call, no key.
Run with apps/perception's interpreter (the gateway library's fakes and runfile are on its path through the script).
"""

import json
import signal
import sys
import threading
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[3]
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(REPO / "libs" / "modelgate" / "tests"))

VARIANTS = {"perfect": {}, "empty": {"empty_one_in": 5}, "offset": {"offset_px": (12.0, 0.0)}, "wrong-colour": {"relabel": {"blue-cube": "green cube"}}, "green-called-red": {"relabel": {"green-cube": "red cube"}}, "late": {"delay_s": 3.0}}


def serve(directory, variant: str = "perfect") -> int:
    import blob
    import fakes
    import oracle
    import world
    objects = world.objects()
    model = blob.BlobOracle(objects, (640, 480), oracle.Variant(variant, **VARIANTS[variant]))
    provider = fakes.FakeProvider(model.respond)
    d = Path(directory)
    (d / "fake-gateway.url").write_text(provider.url)
    stopped = threading.Event()
    signal.signal(signal.SIGTERM, lambda *_: stopped.set())
    print(f"oracle gateway ({variant}, reads the picture) at {provider.url}", flush=True)
    stopped.wait()
    (d / "fake-gateway.requests").write_text(str(len(provider.requests)))
    (d / "oracle-answers.json").write_text(json.dumps([{"named": [{k: n[k] for k in ("id", "label", "px")} for n in named]} for _, named in model.log], indent=1))
    provider.close()
    return 0
