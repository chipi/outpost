"""The training runs' API (RFC-0057 step 3): `GET /api/v1/training` lists what an import left under <data>/training, newest import first; `GET /api/v1/training/<job id>`
returns the receipt, result.json's fields, the recipe, the lock, the curves exactly as curves.json holds them and the trainer's metrics labelled as its own words.
A job id that is not 64 hex is 400, an unknown one 404, a damaged folder a coded 409 that the list marks and goes on past. The Observatory only reads: nothing under
training/ or models/ changes, and a .pt (a pickle) is never opened, proved by a pickle that would write a marker file.
Run: cd apps/observatory && uv run python tests/test_training.py"""

import hashlib
import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path

import training_fixtures as F
from helpers import Checks, catalog, get, serve

check = Checks("TRAINING")


def tree(root: Path) -> dict:
    return {str(p.relative_to(root)): hashlib.sha256(p.read_bytes()).hexdigest() for p in sorted(root.rglob("*")) if p.is_file()}


with tempfile.TemporaryDirectory() as tmp:
    tmp = Path(tmp)
    data = tmp / "data"
    data.mkdir()
    marker = tmp / "pickle-ran.marker"
    odd = [[0, 1.5], [10, 2.5]]
    curves = {"Train/mean_reward": [[0, -37.3], [100, -5.2], [199, 12.5]], "Info/learning_rate": [[0, 0.001], [199, 0.0001]], "Odd/not pairs": [1, 2, 3], "Odd/pairs": odd}
    a = F.make_run(data, 1, imported_at="2026-12-26T12:00:00Z", curves=curves, pt=F.pickle_that_writes(marker))
    b = F.make_run(data, 2, state="stopped_with_checkpoint", late=True, imported_at="2026-12-26T14:00:00Z", trainer={"name": "rented-box", "kind": "ssh"})
    c = F.make_run(data, 3, state="interrupted", imported_at="2026-12-26T13:00:00Z", result_over={"trainer_metrics": None}, robot="ev3", layer="navigator")
    (data / "training" / f".{a}.stage123").mkdir()                                   # an import in progress: not a run
    (data / "training" / "not-a-job-id").mkdir()
    # damaged folders: each a different way
    d_missing = F.make_run(data, 10, drop=("curves.json",))
    d_json = F.make_run(data, 11)
    (data / "training" / d_json / "result.json").write_text("{not json")
    d_shape = F.make_run(data, 12, result_over={"state": 7})
    d_wrong = F.make_run(data, 13, receipt_over={"job_id": F.job_id(99)})
    d_curves = F.make_run(data, 14)
    (data / "training" / d_curves / "curves.json").write_text("[1, 2]")
    d_link = F.make_run(data, 15)
    (data / "training" / d_link / "curves.json").unlink()
    (data / "training" / d_link / "curves.json").symlink_to(tmp / "elsewhere.json")
    (tmp / "elsewhere.json").write_text("{}")
    before = tree(data)

    cat = catalog(data)
    cat.scan()
    httpd, base = serve(cat, follow=False)
    try:
        st, lst, _ = get(base, "/api/v1/training")
        rows = {r["job_id"]: r for r in lst["training"]}
        check("the list is 200 and holds one row per job-id folder: the three runs and the six damaged", st == 200 and len(rows) == 9, (st, sorted(r[:8] for r in rows)))
        check("a staging folder and a folder that is not a job id are not listed", f".{a}.stage123" not in rows and "not-a-job-id" not in rows)
        good = [r for r in lst["training"] if not r["damaged"]]
        check("newest import first, then the damaged ones last", [r["job_id"] for r in good] == [b, c, a] and all(r["damaged"] for r in lst["training"][3:]),
              [(r["job_id"][:6], r.get("imported_at")) for r in lst["training"]])
        check("a row has job_id, state, late, trainer name and kind, owner, imported_at, model_sha256, robot and layer",
              rows[a] == {"job_id": a, "damaged": False, "state": "done", "late": False, "trainer": {"name": "this-laptop", "kind": "local"}, "owner": "the-operator",
                          "imported_at": "2026-12-26T12:00:00Z", "model_sha256": hashlib.sha256(b"model-1").hexdigest(), "robot": "duck", "layer": "local_controller"}, rows[a])
        check("a late run says so, a trainer with no owner has none, the robot and layer are the receipt's",
              rows[b]["late"] is True and rows[b]["owner"] is None and rows[b]["state"] == "stopped_with_checkpoint" and rows[b]["trainer"] == {"name": "rented-box", "kind": "ssh"}
              and (rows[c]["robot"], rows[c]["layer"]) == ("ev3", "navigator"), (rows[b], rows[c]))
        codes = {j: rows[j]["code"] for j in (d_missing, d_json, d_shape, d_wrong, d_curves, d_link)}
        check("each damaged folder is a row marked damaged with a code and a why; the list still came",
              codes == {d_missing: "unreadable", d_json: "bad_json", d_shape: "bad_shape", d_wrong: "wrong_job", d_curves: "bad_shape", d_link: "unreadable"}
              and all(rows[j]["why"] for j in codes), codes)

        st, run, _ = get(base, f"/api/v1/training/{a}")
        check("a run: the receipt as written, the result's fields, the recipe, the lock", st == 200 and run["job_id"] == a and run["receipt"] == json.loads((data / "training" / a / "receipt.json").read_text())
              and run["recipe"] == F.RECIPE and run["lock_sha256"] == "1" * 64 and run["result"]["state"] == "done" and run["result"]["trainer"]["name"] == "this-laptop"
              and "recipe" not in run["result"], run.keys() if isinstance(run, dict) else run)
        check("the curves are curves.json, unchanged, and a curve that is not pairs passes through too", run["curves"] == curves, run["curves"])
        check("the trainer's metrics are labelled as its own words", run["trainer_metrics"] == {"label": "the trainer's own words; the lab did not check them", "by": "trainer", "value": {"mean_reward": 12.5}}
              and run["reported_hardware"]["by"] == "trainer" and run["reported_hardware"]["value"] == "a test machine", (run["trainer_metrics"], run["reported_hardware"]))
        check("a run with no metrics has none", get(base, f"/api/v1/training/{c}")[1]["trainer_metrics"] is None)
        check("a late run's detail says late", get(base, f"/api/v1/training/{b}")[1]["result"]["late"] is True)

        st, body, _ = get(base, "/api/v1/training/abc")
        check("a job id that is not 64 hex is 400", st == 400 and "64 hex" in body["error"], (st, body))
        for bad in ("..", "%2e%2e", "Z" * 64, "A" * 64, "a" * 63, "a" * 65):
            check(f"id {bad!r} is 400 (never a path)", get(base, f"/api/v1/training/{bad}")[0] == 400, get(base, f"/api/v1/training/{bad}")[0])
        st, body, _ = get(base, f"/api/v1/training/{'0' * 64}")
        check("an unknown job id is 404", st == 404 and "no training run" in body["error"], (st, body))
        for j, code in codes.items():
            st, body, _ = get(base, f"/api/v1/training/{j}")
            check(f"a damaged folder ({code}) is 409 with its code and a message naming the folder", st == 409 and body["code"] == code and j in body["error"], (st, body))
        check("the list still answers after the damaged folders were asked for", get(base, "/api/v1/training")[0] == 200)

        check("a POST to the route is refused", get(base, "/api/v1/training", body={})[0] == 405)
        check("the page routes: the list 200, a run 200, a bad id 400, an unknown one 404",
              [get(base, p)[0] for p in ("/training", f"/training/{a}", "/training/abc", f"/training/{'0' * 64}")] == [200, 200, 400, 404])
        check("a damaged folder's page is served (the page says why)", get(base, f"/training/{d_json}")[0] == 200)
        check("a trailing slash goes to the page's own address", get(base, "/training/")[0] in (200, 301))

        check("the .pt was never opened: no marker, and nothing read it", not marker.exists())
        live = subprocess.run([sys.executable, "-c", f"import pickle; pickle.load(open({str(data / 'training' / a / 'model_200.pt')!r}, 'rb'))"], capture_output=True)
        check("(the marker pickle does run when something loads it: the check above is not vacuous)", marker.exists() and live.returncode == 0)
        marker.unlink()
        pt = data / "training" / a / "model_200.pt"
        os.chmod(pt, 0)
        try:
            ok = get(base, f"/api/v1/training/{a}")[0] == 200 and get(base, "/api/v1/training")[0] == 200
        finally:
            os.chmod(pt, 0o644)
        check("a .pt that cannot be opened at all changes nothing", ok)
        check("the Observatory wrote nothing: training/ is byte for byte what the fixture left (a marker run apart)", {k: v for k, v in tree(data).items()} == before)
        check("... and made no models/ folder", not (data / "models").exists())
    finally:
        httpd.shutdown()

check.done()
