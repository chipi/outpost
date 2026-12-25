"""`modelgate serve --config FILE`: start the proxy. The token is read once at the start (the proxy refuses to start without it); the segment's key is read
for each call, so a rotated key file is used by the next call and the key is never held in the process between calls."""

import argparse
import signal
import sys
import threading

from outpost_modelgate.keyfile import KeyFileError, read_key_file

from . import __version__
from .config import ConfigError, load
from .server import build


def serve(config) -> int:
    try:
        token = read_key_file(config.token_file)
        read_key_file(config.key_file)      # fail at the start, not at the first call; the value is dropped at once
    except KeyFileError as e:
        print(f"modelgate: {e}", file=sys.stderr)
        return 2
    srv, proxy = build(config, token)
    host, port = srv.server_address[:2]
    print(f"modelgate {__version__} serving http://{host}:{port}{'/v1/chat/completions'}; ledger {proxy.ledger.path}", flush=True)
    stop = threading.Event()
    for sig in (signal.SIGINT, signal.SIGTERM):
        signal.signal(sig, lambda *_: stop.set())
    t = threading.Thread(target=srv.serve_forever, daemon=True)
    t.start()
    stop.wait()
    srv.shutdown()
    proxy.ledger.close()
    return 0


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="modelgate")
    sub = ap.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("serve", help="serve OpenAI chat/completions in front of LiteLLM (RFC-0052 section 2.2)")
    s.add_argument("--config", required=True, help="the proxy's JSON config file (CONTRACT.md lists its keys)")
    args = ap.parse_args(argv)
    try:
        config = load(args.config)
    except ConfigError as e:
        print(f"modelgate: {e}", file=sys.stderr)
        return 2
    return serve(config)


if __name__ == "__main__":
    sys.exit(main())
