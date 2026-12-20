"""A robot's picture for its registration (`image`, runfile.registry): a still of its 3D model as Mission Control's Body tab draws it, with no
labels and no joint dots, cropped square around the model and written as robots/<robot>/image.png. Rendered once, by a person or an agent,
and checked in: the pages show the file and never render a model per row (ADR-0021 decision 3).

    cd apps/observatory && uv run --frozen python ../../scripts/robot_image.py --mc http://127.0.0.1:8060 duck nxt-shooterbot ev3-base

The Mission Control named must have each robot registered (its Body tab draws it); nothing is changed there. Runs in the Observatory's
environment (Playwright, as the page tests use it); OBSERVATORY_CHROMIUM names a Chromium when Playwright's own is not installed."""

import argparse
import json
import os
import sys
from pathlib import Path

from playwright.sync_api import sync_playwright

REPO = Path(__file__).resolve().parents[1]


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--mc", default="http://127.0.0.1:8060", help="a Mission Control whose Body tab draws the robots")
    ap.add_argument("--out", type=Path, help="write here instead of each robot's folder (a robot's picture is <out>/<robot>.png)")
    ap.add_argument("robots", nargs="+", help="robot ids, as Mission Control lists them; each must be a registered robot's folder under robots/")
    a = ap.parse_args(argv)
    chromium = os.environ.get("OBSERVATORY_CHROMIUM")
    with sync_playwright() as pw:
        b = pw.chromium.launch(**({"executable_path": chromium} if chromium else {}))
        page = b.new_page(viewport={"width": 1200, "height": 900}, color_scheme="dark", device_scale_factor=1)
        page.add_init_script("try { localStorage.setItem('rl.theme', 'dark'); } catch (e) {}")
        for rid in a.robots:
            target = (a.out / f"{rid}.png") if a.out else REPO / "robots" / rid / "image.png"
            if not a.out and not (REPO / "robots" / rid / "registration.json").is_file():
                print(f"FAIL {rid}: robots/{rid}/registration.json does not exist", file=sys.stderr)
                return 1
            page.goto(f"{a.mc}/#robot/{rid}/body", wait_until="load")
            page.wait_for_selector("#rp-body-view canvas", state="visible", timeout=30000)
            page.wait_for_timeout(4000)
            page.add_style_tag(content=".bl, .bodytools, .bl-dots, .bl-tip { display: none !important; }")
            page.wait_for_timeout(300)
            canvas = page.locator("#rp-body-view canvas").first
            box = canvas.bounding_box()
            side = min(box["width"], box["height"]) * 0.8
            clip = {"x": box["x"] + (box["width"] - side) / 2, "y": box["y"] + (box["height"] - side) / 2, "width": side, "height": side}
            target.parent.mkdir(parents=True, exist_ok=True)
            page.screenshot(path=str(target), clip=clip, scale="css")
            print(json.dumps({"robot": rid, "image": str(target), "clip": {k: round(v) for k, v in clip.items()}}))
        b.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
