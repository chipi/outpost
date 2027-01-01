#!/usr/bin/env python3
"""Look at one recorded run in the Observatory: what it did, what went wrong, and pictures of chosen moments.

    look.py DATA                                   the runs in a data folder (the folder that holds runs/)
    look.py DATA RUN [--at 71.5,480] [--out DIR]   the run's events, anomalies and tightest point; a picture of the page at each moment

It serves DATA itself on a free loopback port with an index of its own in --out, and stops that server at the end. DATA is only read.
--keep [HOURS] leaves the server up (2 hours without a number) and prints its address and process id, for a person to open. Needs `make sync-observatory` in this checkout."""

import argparse
import json
import os
import socket
import subprocess
import sys
import tempfile
import time
import urllib.request
from collections import Counter
from pathlib import Path

REPO = Path(__file__).resolve().parents[4]
BIN = REPO / "apps/observatory/.venv/bin"
SERVE = r"""
import os, sys, threading, time
from observatory.cli import main
parent, for_s, bind = int(sys.argv[1]), float(sys.argv[2]), sys.argv[3]
def watch():        # it ends with the process that started it (parent 0: nobody waits for it), however that one ended, and at its time
    end = time.monotonic() + for_s
    while time.monotonic() < end and parent in (0, os.getppid()):
        time.sleep(0.5)
    os._exit(0)
threading.Thread(target=watch, daemon=True).start()
sys.argv = ["observatory", "serve", "--bind", bind]
sys.exit(main())
"""
SHOT = r"""
import json, sys
from playwright.sync_api import sync_playwright
base, scene, key, times, out, view, chromium = json.loads(sys.argv[1])
with sync_playwright() as p:
    b = p.chromium.launch(executable_path=chromium or None, args=["--use-gl=swiftshader", "--enable-webgl", "--ignore-gpu-blocklist"])
    g = b.new_page(viewport={"width": 1600, "height": 950})
    bad = []
    g.on("pageerror", lambda e: bad.append(str(e)[:300]))
    g.goto(f"{base}/web/three/#scenes")
    g.click(f'a[href*="{key.split("/")[-1]}"]', timeout=20000)
    g.wait_for_timeout(8000)
    for t in times:
        g.evaluate("([t, v]) => { location.hash = location.hash.replace(/&(t|view)=[^&]*/g, '') + `&view=${v}&t=${t}` }", [t, view])
        g.wait_for_timeout(4000)
        f = f"{out}/{key.split('/')[-1]}-{t:g}s.png"
        g.screenshot(path=f)
        print("picture", f)
    b.close()
    for e in dict.fromkeys(bad):
        print("PAGE ERROR", e)
    sys.exit(1 if bad else 0)
"""


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("data", type=Path)
    ap.add_argument("run", nargs="?", help="the run's key (robot/scene/run), or its last part")
    ap.add_argument("--at", default="", help="seconds into the run, comma-separated")
    ap.add_argument("--view", default="top", choices=("top", "three", "3d", "eye", "chase"))
    ap.add_argument("--out", type=Path)
    ap.add_argument("--keep", nargs="?", type=float, const=2.0, metavar="HOURS")
    a = ap.parse_args()
    if not (a.data / "runs").is_dir():
        sys.exit(f"{a.data} holds no runs/ folder: name the data folder, not a run")
    if not (BIN / "observatory").exists():
        sys.exit(f"no {BIN}: run `make sync-observatory` in {REPO}")
    home = Path(os.environ.get("TMPDIR") or Path.home() / ".cache/robotics-lab-tests")
    home.mkdir(parents=True, exist_ok=True)
    out = a.out or Path(tempfile.mkdtemp(prefix="look-", dir=home))
    out.mkdir(parents=True, exist_ok=True)
    env = dict(os.environ, OBSERVATORY_DATA=str(a.data.resolve()), OBSERVATORY_INDEX=str(out.resolve() / "index.sqlite"), OUTPOST_INSTALLATION="/nonexistent/installation.json")
    subprocess.run([BIN / "observatory", "index"], env=env, check=True, stdout=subprocess.DEVNULL)
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    base = f"http://127.0.0.1:{port}"
    log = open(out / "server.log", "w")
    server = subprocess.Popen([BIN / "python", "-c", SERVE, str(0 if a.keep else os.getpid()), str((a.keep or 2.0) * 3600), f"127.0.0.1:{port}"], env=env, stdout=log, stderr=log, start_new_session=bool(a.keep))

    def get(path: str):
        with urllib.request.urlopen(base + "/api/v1" + path, timeout=60) as r:
            return json.load(r)

    code = 0
    try:
        for _ in range(100):
            try:
                get("/health")
                break
            except OSError:
                if server.poll() is not None:
                    sys.exit(f"the Observatory ended: see {out}/server.log")
                time.sleep(0.2)
        rows = get("/runs")
        rows = rows["runs"] if isinstance(rows, dict) else rows
        keys = [r["key"] for r in rows]
        if not a.run:
            for r in rows:
                print(r["key"], r.get("outcome") or r.get("verdict") or "not judged")
            print(f"{len(rows)} runs")
        else:
            hit = [k for k in keys if k == a.run or k.split("/")[-1] == a.run]
            if len(hit) != 1:
                sys.exit(f"{a.run!r} names {len(hit)} runs; the folder has: {', '.join(keys[:20])}")
            key = hit[0]
            ev = get(f"/runs/{key}/events")
            ev = ev["events"] if isinstance(ev, dict) else ev
            print("run", key)
            print("true position:", "recorded" if any(p is not None for p in get(f"/runs/{key}/frames")["truth"]) else "NOT recorded: no error and no clearance can be read from this run")
            print("events:", ", ".join(f"{n} {k}" for k, n in Counter(e.get("kind") or e.get("event") for e in ev).most_common(14)))
            for what in ("tightest", "anomalies"):
                try:
                    print(f"{what}:", json.dumps(get(f"/runs/{key}/{what}"))[:1500])
                except OSError as e:
                    print(f"{what}: not available ({e})")
            times = [float(t) for t in a.at.split(",") if t]
            if times:
                chromium = os.environ.get("OBSERVATORY_CHROMIUM") or ("/usr/bin/chromium" if Path("/usr/bin/chromium").exists() else "")
                code = subprocess.run([BIN / "python", "-c", SHOT, json.dumps([base, key.split("/")[1], key, times, str(out.resolve()), a.view, chromium])]).returncode
    finally:
        if a.keep:
            print(f"left up for {a.keep:g} h: {base}/ (process {server.pid}; stop it sooner with: kill {server.pid})")
        else:
            server.terminate()
            server.wait(10)
    print("LOOK", "DONE" if code == 0 else "FAIL", "in", out)
    return code


if __name__ == "__main__":
    sys.exit(main())
