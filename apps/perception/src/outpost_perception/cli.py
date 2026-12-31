"""`outpost-perception serve`: the host service's program (RFC-0053 3.1, 3.3). Started with its profile path and the face's image socket as arguments (no installation, no truth, no token: the
host service gives it a replaced environment, `runfile.childenv.perception_env`), it checks that the profile fits the model and that the image socket answers, binds its control seam on a loopback
port, writes its address file (the host service waits for it, as for a reader), and waits. It asks a model only between a controller's `record.start` and `record.stop`.

    outpost-perception serve --profile P --image-socket S --state DIR --address-file F --gateway-base URL --model ALIAS --coords CONVENTION [--free] [--navigator-socket N] [--keep-frames DIR] [--name N] [--ready-s 30]

The gateway is the installation's `gateway` block, which the host service reads and hands over: the base, the segment's alias and its coordinate convention as arguments, the key file's path in
`OUTPOST_MODELGATE_KEY_FILE_VISION`.

Exit 2 and one `outpost-perception:` line on stderr for what stops it from starting: a profile it cannot read, a key file it cannot use, a camera that does not fit the model's size limit,
an image socket that does not answer. A failure here fails the perception row, never the robot's `up` (RFC-0053 3.3).
"""

import argparse
import functools
import json
import os
import signal
import sys
import threading
import time
from pathlib import Path

from outpost_modelgate.keyfile import KeyFileError

from outpost_perception import CONTROL_CONTRACT, PROTOCOL, ask, config, control, convert, gatewayconf, imageclient, look, record, runclock, seam

STEPPED_IMAGE_S = 60.0      # a stepped run stands still while the machine holds the simulator: only the clock's own limit ends the wait for a picture
READY_S = 30.0      # chosen, as the reader's and the face's: the face binds its socket after the host service started the robot


def die(message: str):
    print(f"{PROTOCOL}: {message}", file=sys.stderr, flush=True)
    raise SystemExit(2)


def check_size(cfg: config.Config, registry, segment: str | None = None) -> None:
    """The camera's size against the model's limit, once, at start (RFC-0053 4.3, Size): a profile that does not fit fails early and not as a `refused` on every call."""
    entry, why = registry.resolve(segment or cfg.segment)
    if entry is None:
        die(why)
    side = max(cfg.width_px, cfg.height_px)
    if side > entry.max_side_px:
        die(f"sensors.{cfg.camera} is {cfg.width_px}x{cfg.height_px}: its longest side {side} px is over {entry.alias}'s limit of {entry.max_side_px} px; the face and this process do not resize")


def wait_for_image(path, ready_s: float) -> None:
    end = time.monotonic() + ready_s
    last = None
    while True:
        try:
            imageclient.hello(path, timeout=3.0)
            return
        except imageclient.ImageError as exc:
            last = exc
        if time.monotonic() > end:
            die(str(last))
        time.sleep(0.2)


def build(args, registry, key, gateway=None, look_gateway=None):
    """The process's parts: (the control server, the asker's factory). `gateway`: a test's own; None builds the library's from `registry`."""
    cfg = config.load(args.profile)
    check_size(cfg, registry)
    clock = runclock.RunClock(args.clock) if getattr(args, "clock", None) else None
    if clock is not None and cfg.answer_delay_s is None:
        raise config.ConfigError("the profile's perception sensor gives no answer_delay_s: a stepped run (RFC-0062) needs to know how long an answer takes")
    gw = gateway or gatewayconf.gateway_for(registry, clock)
    timing = {} if clock is None else {"clock_ns": clock.time_ns, "stepped": True}
    rec = record.Recording(Path(args.state) / "recordings", cfg.segment, stand_in=getattr(args, "stand_in", False), **timing)
    asker = ask.Asker(cfg, args.image_socket, gw, key, rec, keep_frames=getattr(args, "keep_frames", None), free=getattr(args, "free", False), keep_depth=True, run_clock=clock,
                      **({} if clock is None else {"image": functools.partial(imageclient.image, timeout=STEPPED_IMAGE_S)}), say=lambda m: print(f"{PROTOCOL}: {m}", file=sys.stderr, flush=True))

    looks = getattr(args, "look_model", None)
    seeing = None
    if clock is None:                   # a stepped run's clock stands still while a model works: nobody watches one
        if looks:
            reg = gatewayconf.registry(args.gateway_base, looks, args.look_coords)
            check_size(cfg, reg, "vision.detect")
            seeing = look.Look(cfg, args.image_socket, look_gateway or gatewayconf.gateway_for(reg), key, looks, say=asker._say)
        else:
            seeing = look.Look(cfg, args.image_socket)

    def make_loop(max_s, max_usd=None, names=()):
        asker.begin(max_s, max_usd, names)
        return ask.Loop(asker)

    ctl = control.Control(rec, make_loop, say=asker._say, pictures=asker.pictures, costs=not getattr(args, "stand_in", False), free=getattr(args, "free", False), look=seeing,
                                can_name=lambda names: cfg.unlisted is not None or all(convert.kind_of(n, cfg.vocabulary) for n in names))
    if seeing is not None and looks == args.model:
        seeing.held = lambda: ctl.loop is not None
    return cfg, ctl, asker


def serve(args, registry=None, key=None, gateway=None) -> None:
    try:
        if registry is None:
            registry, key = gatewayconf.from_arguments(args.gateway_base, args.model, args.coords)
        cfg, ctl, asker = build(args, registry, key, gateway)
    except (config.ConfigError, KeyFileError, ValueError) as exc:
        die(str(exc))
    wait_for_image(args.image_socket, args.ready_s)
    server = control.Server(ctl)
    threading.Thread(target=server.serve_forever, name="perception-control", daemon=True).start()
    try:
        navigator = seam.Server(args.navigator_socket, cfg, asker).start() if args.navigator_socket else None
    except OSError as exc:
        die(f"the navigator's socket {args.navigator_socket}: {exc}")
    address = Path(args.address_file)
    tmp = address.with_name(address.name + ".tmp")
    tmp.write_text(json.dumps({"name": args.name, "pid": os.getpid(), "control": server.address, "contract": CONTROL_CONTRACT, "image": str(args.image_socket),
                               "recordings_dir": str(Path(args.state) / "recordings"), "labels": cfg.labels, "segment": cfg.segment, "look": ctl.look is not None,
                               **({"navigator_socket": str(args.navigator_socket)} if navigator else {})}))
    tmp.replace(address)        # whole or not at all: the host service reads it as soon as it exists
    print(f"{PROTOCOL}: control {server.address}, image socket {args.image_socket}, segment {cfg.segment}", file=sys.stderr, flush=True)
    stopped = threading.Event()
    signal.signal(signal.SIGTERM, lambda *_: stopped.set())
    try:
        stopped.wait()
    except KeyboardInterrupt:
        pass
    finally:
        ctl.stop()
        server.shutdown()
        if navigator:
            navigator.stop()
        address.unlink(missing_ok=True)


def main(argv=None) -> None:
    ap = argparse.ArgumentParser(prog=PROTOCOL, description=__doc__.split("\n")[0])
    sub = ap.add_subparsers(dest="command", required=True)
    s = sub.add_parser("serve", help="serve the control seam and ask a model between a controller's record.start and record.stop")
    s.add_argument("--profile", required=True, type=Path, help="the robot's profile file: its sim variant's perception and depth_image sensors")
    s.add_argument("--image-socket", required=True, type=Path, help="the face's image socket (RFC-0053 4.3), which this process alone holds")
    s.add_argument("--navigator-socket", type=Path, help="serve the perception seam (RFC-0053 3.2) on this Unix socket, for the robot's navigator (its `--perception`); none: no seam")
    s.add_argument("--state", required=True, type=Path, help="the folder of this process's recordings (state/recordings)")
    s.add_argument("--address-file", required=True, type=Path, help="where the control address is written, whole, when the process is ready")
    s.add_argument("--gateway-base", help="the installation's gateway.base_url")
    s.add_argument("--model", help="the alias of the model this process asks (the installation's first gateway alias)")
    s.add_argument("--coords", help="that alias's coordinate convention: pixels, xy1000 or yx1000")
    s.add_argument("--look-model", help="the alias of a free model that names what the camera sees for a person who watches (look.py); none: what stands there is marked, and not named")
    s.add_argument("--look-coords", help="that alias's coordinate convention for a box")
    s.add_argument("--stand-in", action="store_true", help="the gateway is a test's fake (the installation's gateway.stand_in): every recording says so, and its run is never labelled live")
    s.add_argument("--free", action="store_true", help="the installation says this model costs nothing (gateway.free): a reply that names no price counts as 0 against the goal's spending limit, not at the assumed price")
    s.add_argument("--keep-frames", type=Path, help="a diagnostic: keep every frame sent to the model in this folder, named by its image_sha256 (the call record's), with each frame's depth beside it as <image_sha256>.depth.png")
    s.add_argument("--clock", type=Path, metavar="SOCK", help="a stepped run's clock (RFC-0062), served by the simulator's gate program: the asks and the answers follow it")
    s.add_argument("--name", default="perception")
    s.add_argument("--ready-s", type=float, default=READY_S, help="how long to wait for the image socket's hello")
    args = ap.parse_args(argv)
    serve(args)


if __name__ == "__main__":
    main()
