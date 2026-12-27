#!/usr/bin/env python3
"""The judging of recognition.py, on masks drawn here: no simulator, no model, no network, standard library only."""

import hashlib
import json
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import recognition as R  # noqa: E402

W, H = 80, 40


class Grey:
    """What write_png needs of an array."""
    ndim, shape = 2, (H, W)

    def __init__(self, rows):
        self.rows = [type("Row", (), {"tobytes": lambda s, r=r: bytes(r)})() for r in rows]

    def __getitem__(self, y):
        return self.rows[y]


def mask():
    """Object 1 at x 10-19, object 2 (what hides it) at x 20-29, object 3 at x 60-69; all y 10-19."""
    return [[1 if 10 <= x < 20 else 2 if 20 <= x < 30 else 3 if 60 <= x < 70 else 0 for x in range(W)] if 10 <= y < 20 else [0] * W for y in range(H)]


def make_set(d, families):
    for k in ("pictures", "masks"):
        (d / k).mkdir()
    rows = []
    for n, family in enumerate(families):
        for k in ("pictures", "masks"):
            R.write_png(d / k / f"{n:03d}.png", Grey(mask()))
        rows.append({"picture": f"{n:03d}", "family": family, "target": None if family == "not_there" else 1,
                     "sha256": {k: hashlib.sha256((d / k / f"{n:03d}.png").read_bytes()).hexdigest() for k in ("pictures", "masks")}})
    (d / "truth.json").write_text(json.dumps({"set": "test", "pictures": rows}))


def refused(f):
    try:
        f()
    except SystemExit as e:
        return str(e)
    raise AssertionError("not refused")


def main():
    m, there, absent = mask(), {"target": 1}, {"target": None}
    for truth, points, want in (
            (there, [[15, 15]], "right"), (there, [[7, 15]], "right"), (there, [[5, 15]], "nowhere"),
            (there, [[25, 15]], "wrong_object"), (there, [[65, 15]], "wrong_object"), (there, [[15, 15], [65, 15]], "wrong_object"),
            (there, [[15, 15], [45, 35]], "nowhere"), (there, [], "missed"), (there, None, "no_answer"), (there, [[-50, 900]], "nowhere"),
            (absent, [], "right"), (absent, [[15, 15]], "made_up"), (absent, None, "no_answer")):
        got = R.judge(truth, points, m)
        assert got == want, (truth, points, got, want)

    with tempfile.TemporaryDirectory() as t:
        d, families = Path(t), ["plain", "plain", "hidden", "hidden", "not_there", "not_there"]
        make_set(d, families)
        perfect = {f"{n:03d}": [] if f == "not_there" else [[15, 15]] for n, f in enumerate(families)}
        s = R.score(d, perfect)
        assert (s["right"], s["n"]) == (6, 6) and round(s["not_there_share"], 3) == 0.333, s
        planted = {**perfect, "001": [], "002": [[25, 15]], "003": None, "005": [[65, 15]]}
        s = R.score(d, planted)
        assert {r["picture"]: r["outcome"] for r in s["rows"] if r["outcome"] != "right"} == {"001": "missed", "002": "wrong_object", "003": "no_answer", "005": "made_up"}, s
        assert R.score(d, dict.fromkeys(perfect, []))["right"] == 2
        assert (R.score(d, dict.fromkeys(perfect, []), unseeable=True)["right"], R.score(d, perfect, unseeable=True)["right"]) == (6, 2)
        assert "gets 2 of 6" in R.table(s)
        assert "1 pictures have none" in refused(lambda: R.score(d, {k: v for k, v in perfect.items() if k != "003"}))
        (d / "masks" / "000.png").write_bytes((d / "masks" / "000.png").read_bytes() + b"x")
        assert "masks/000.png" in refused(lambda: R.score(d, perfect))
    print("test_recognition PASS")


if __name__ == "__main__":
    main()
