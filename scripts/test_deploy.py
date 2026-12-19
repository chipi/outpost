"""Self-test of scripts/deploy.py (phase 5 item 4c, units C2 and C3), with no Docker: a deploy names its commit and builds that commit's files, not the
working tree's; the overlay holds what the installation file asks of Mission Control's container and nothing of the runs (RFC-0024 question 5); a gate's
socket is mounted without handing the container the robot's own sockets; the record of what is deployed feeds the rollback; a dry run changes nothing.
Run by `make test-deploy`.

    python3 scripts/test_deploy.py"""

import contextlib
import http.server
import io
import json
import os
import shutil
import socket
import sqlite3
import subprocess
import sys
import tempfile
import threading
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import deploy as d  # noqa: E402

failures = []


def check(name, cond, detail=""):
    print(("PASS " if cond else "FAIL ") + name + (f"  [{str(detail)[:200]}]" if detail else ""))
    if not cond:
        failures.append(name)


def sh(*cmd, cwd=None):
    subprocess.run(cmd, cwd=cwd, check=True, capture_output=True, text=True)


def listen(path: Path):
    s = socket.socket(socket.AF_UNIX)
    s.bind(str(path))
    return s


def main_out(*argv) -> tuple:
    out = io.StringIO()
    with contextlib.redirect_stdout(out):
        code = d.main(list(argv))
    return code, out.getvalue()


def tree_files(root: Path) -> list:
    return sorted(str(p.relative_to(root)) for p in root.rglob("*")) if root.exists() else []


with tempfile.TemporaryDirectory() as tmp:
    tmp = Path(tmp)
    # --- a repository with two commits, the working tree ahead of both ----------------------------------------------------
    repo = tmp / "repo"
    for rel, text in {"compose.yml": "name: x\n", "apps/observatory/Dockerfile": "FROM a\n", "apps/mission-control/Dockerfile": "FROM b\n",
                      "libs/web/tokens.css": "one\n", "docs/big.md": "not built\n"}.items():
        (repo / rel).parent.mkdir(parents=True, exist_ok=True)
        (repo / rel).write_text(text)
    sh("git", "init", "-q", "-b", "main", cwd=repo)
    sh("git", "-c", "user.name=t", "-c", "user.email=t@t", "add", ".", cwd=repo)
    sh("git", "-c", "user.name=t", "-c", "user.email=t@t", "commit", "-qm", "one", cwd=repo)
    one = d.resolve_commit("HEAD", repo)
    (repo / "libs/web/tokens.css").write_text("two\n")
    sh("git", "-c", "user.name=t", "-c", "user.email=t@t", "commit", "-qam", "two", cwd=repo)
    two = d.resolve_commit("HEAD", repo)
    (repo / "libs/web/tokens.css").write_text("three, not committed\n")
    S = {**d.DEFAULTS, "deploy_state": str(tmp / "deploy-state"), "robots_dir": str(tmp / "robots"), "control_robots": None, "tokens": "off",
         "installation": str(tmp / "installation.json"), "data": str(tmp / "data"), "index_dir": str(tmp / "vs"), "control_state": str(tmp / "cs"),
         "project": "robotics-lab-test"}

    check("a commit is named by a ref or a sha, and resolved to the whole sha", one != two and len(one) == 40 and d.resolve_commit(one[:10], repo) == one
          and d.resolve_commit("main~1", repo) == one)
    try:
        d.resolve_commit("no-such-commit", repo)
        check("a name that is not a commit is refused", False)
    except d.DeployError as exc:
        check("a name that is not a commit is refused", "not a commit" in str(exc), exc)
    t1, t2 = d.export_tree(S, one, repo), d.export_tree(S, two, repo)
    check("a commit's tree holds that commit's files: not the working tree's, and not another commit's",
          (t1 / "libs/web/tokens.css").read_text() == "one\n" and (t2 / "libs/web/tokens.css").read_text() == "two\n", [(t1 / "libs/web/tokens.css").read_text(), (t2 / "libs/web/tokens.css").read_text()])
    check("only what the images and compose files read is exported", not (t1 / "docs").exists() and (t1 / "compose.yml").is_file() and (t1 / ".deployed-from").read_text().strip() == one)
    (t1 / "libs/web/tokens.css").write_text("edited\n")
    check("an export that is there is reused as it is (a rollback builds what was built), under the sha's own folder", d.export_tree(S, one, repo) == t1
          and (t1 / "libs/web/tokens.css").read_text() == "edited\n" and t1.name == one[:12])

    # --- the installation, the overlay -----------------------------------------------------------------------------------------------
    folder = tmp / "duck-folder"
    folder.mkdir()
    (folder / "registration.json").write_text("{}")
    gate_dir = tmp / "gate-only"
    gate_dir.mkdir()
    gate = gate_dir / "gate.sock"
    keep = [listen(gate)]
    state = tmp / "state"
    inst_file = tmp / "installation.json"
    inst_file.write_text(json.dumps({"installation": 1, "data": str(tmp / "data"), "index": str(tmp / "idx.sqlite"), "observatory": "http://127.0.0.1:18070",
                                     "state": str(state), "robots": {"duck": {"navigator": "127.0.0.1:18061", "gate": str(gate), "registration": str(folder / "registration.json"),
                                                                              "profile": str(state / "profiles" / "duck")}}}))
    inst = d.inst_mod.load(inst_file)
    mounts, notes = d.installation_mounts(inst, create=False)
    text = "\n".join(mounts)
    check("a dry look makes no folder: the profile store is a note until it is there", not (state / "profiles").exists() and any("profile store" in n for n in notes), notes)
    mounts, notes = d.installation_mounts(inst, create=True)
    text = "\n".join(mounts)
    check("the profile store is made when asked", (state / "profiles").is_dir())
    check("the installation file, the gate's folder (only the gate lives there), the robot's folder and the store are mounted at the same paths",
          all(f'source: "{p}", target: "{p}"' in text for p in (inst_file, gate_dir, folder, state / "profiles")), mounts)
    ro = {p: f'source: "{p}", target: "{p}", read_only: true' in text for p in (inst_file, folder, gate_dir, state / "profiles")}
    check("the installation and the robot's folder are read only; the gate's folder and the profile store are not (a socket is written to; versions are saved)",
          ro[inst_file] and ro[folder] and not ro[gate_dir] and not ro[state / "profiles"], ro)
    check("no mount makes a path that is not there (create_host_path false): a missing socket is an error, not a folder", all("create_host_path: false" in m for m in mounts))
    check("Mission Control gets no data folder, no index (RFC-0024 question 5: it reads runs through the Observatory's API)",
          str(tmp / "data") not in text and str(tmp / "idx.sqlite") not in text)

    shared = tmp / "duck-sim"
    shared.mkdir()
    gate2 = shared / "duck-a-gate.sock"
    keep += [listen(gate2), listen(shared / "duck-a.sock")]
    inst2 = d.inst_mod.parse({"installation": 1, "robots": {"duck": {"gate": str(gate2)}}}, tmp / "i2.json")
    m2, n2 = d.installation_mounts(inst2, create=False)
    t2s = "\n".join(m2)
    check("a gate's folder that holds the robot's own socket is not handed over: the gate's socket alone is mounted, and it is said",
          f'source: "{gate2}"' in t2s and f'source: "{shared}"' not in t2s and any("duck-a.sock" in n for n in n2), (m2, n2))
    gate2.unlink()
    m3, n3 = d.installation_mounts(inst2, create=False)
    check("... and with no gate socket yet it is not mounted at all, and it is said", not any(str(shared) in m for m in m3) and any("NOT mounted" in n for n in n3), (m3, n3))

    # a robot with environments: its gate is the host service's (ADR-0040 decision 11), in the sim folder of the service's slot folder, beside the robot's own sockets;
    # the slot folder itself holds the truth token (up.json) and is never mounted
    st4 = tmp / "st4"
    slot_dir = st4 / "host" / "duck-pollen"
    svc_dir = slot_dir / "sim"
    svc_dir.mkdir(parents=True)
    (slot_dir / "up.json").write_text('{"truth_token": "secret"}')
    svc_gate = svc_dir / "duck-a-gate.sock"
    keep += [listen(svc_gate), listen(svc_dir / "duck-a.sock")]
    rows = {"environments": [{"robot": "duck", "environment": "pollen", "up": True, "gate": str(svc_gate)},
                             {"robot": "nxt-shooterbot", "environment": "mujoco", "up": True, "gate": "127.0.0.1:8001"},
                             {"robot": "ev3-base", "environment": "mujoco", "up": False}]}

    class Service(http.server.BaseHTTPRequestHandler):
        def do_GET(self):
            body = json.dumps(rows).encode()
            self.send_response(200)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, *_):
            pass

    httpd = http.server.HTTPServer(("127.0.0.1", 0), Service)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    host = f"http://127.0.0.1:{httpd.server_address[1]}"
    inst4 = d.inst_mod.parse({"installation": 1, "state": str(st4), "robots": {"duck": {}, "nxt-shooterbot": {}, "ev3-base": {}, "dead": {}},
                              "environments": [{"robot": r_, "environment": e_, "host": h_} for r_, e_, h_ in
                                               (("duck", "pollen", host), ("nxt-shooterbot", "mujoco", host), ("ev3-base", "mujoco", host), ("dead", "pollen", "http://127.0.0.1:1"))]},
                             tmp / "i4.json")
    sim_of = lambda robot: st4 / "host" / f"{robot}-pollen" / "sim"      # the host service's folder for the duck's sockets (libs/simhost drivers.py, Pollen._host)

    def folder_mounts(ms, folder):
        return [m for m in ms if f'source: "{folder}", target: "{folder}"' in m]

    m4, n4 = d.installation_mounts(inst4, create=False)
    t4 = "\n".join(m4)
    check("a robot with an environment that is up: the FOLDER the host service keeps its gate socket in is mounted, once, read only (a socket connects through a read only mount)",
          len(folder_mounts(m4, svc_dir)) == 1 and "read_only: true" in folder_mounts(m4, svc_dir)[0] and "create_host_path: false" in folder_mounts(m4, svc_dir)[0], m4)
    check("... not the socket file, and not the service's slot folder (it holds the truth token, up.json: the container must never read it)",
          f'source: "{svc_gate}"' not in t4 and not folder_mounts(m4, slot_dir) and "up.json" not in t4, m4)
    check("a LEGO robot's gate is host:port on the host's own network: nothing to mount and nothing to say, up or not", "8001" not in t4 and "nxt-shooterbot" not in t4
          and not any("mujoco" in n for n in n4), n4)
    check("a host service that does not answer: the folder is mounted all the same (its place is the installation's, not the service's answer)",
          len(folder_mounts(m4, sim_of("dead"))) == 1, m4)
    rows["environments"][0].pop("gate")
    rows["environments"][0]["up"] = False
    shutil.rmtree(slot_dir)
    m5, n5 = d.installation_mounts(inst4, create=False)
    check("a robot DOWN at deploy time, its folder not made yet: still mounted (a robot brought up after the deploy is reached without a deploy), and a look makes no folder",
          len(folder_mounts(m5, svc_dir)) == 1 and not svc_dir.exists() and not any("bring it up, then deploy again" in n for n in n5), (m5, n5))
    m6, n6 = d.installation_mounts(inst4, create=True)
    check("... and at the deploy the folder is made, so the mount has a source (create_host_path stays false)", svc_dir.is_dir() and len(folder_mounts(m6, svc_dir)) == 1, m6)
    ino = svc_dir.stat().st_ino
    d.installation_mounts(inst4, create=True)
    keep += [listen(svc_gate)]
    svc_gate.unlink()
    keep += [listen(svc_gate)]
    check("the folder is the same directory after another deploy and a socket made, removed and made again in it (a bind mount follows the inode; the host service only unlinks and "
          "binds files there, it removes no folder)", svc_dir.stat().st_ino == ino and svc_gate.exists())
    httpd.shutdown()
    for s_ in keep:
        s_.close()

    ov = d.overlay({**S, "viewer_port": 18070, "control_port": 18060, "robots_dir": "/r"}, inst, t2, mounts, "actions")
    check("both containers share the host's network and publish no port (the published ones are reset)", ov.count("network_mode: host") == 2 and ov.count("ports: !reset []") == 2)
    check("both listen on loopback only: the Observatory's command says 127.0.0.1 and its port, Mission Control's environment too",
          '"--bind", "127.0.0.1:18070"' in ov and 'MISSION_CONTROL_BIND: "127.0.0.1:18060"' in ov and "0.0.0.0" not in ov)
    check("the Observatory is told where Mission Control is; the health checks name the ports", 'OBSERVATORY_CONTROL: "http://127.0.0.1:18060"' in ov
          and "127.0.0.1:18070/api/v1/health" in ov and "127.0.0.1:18060/api/v1/health" in ov)
    check("Mission Control reads the installation by its own path, with HOME set so `~` means the same", f'OUTPOST_INSTALLATION: "{inst_file}"' in ov and "HOME:" in ov)
    check("tokens for actions: MISSION_CONTROL_REQUIRE_TOKENS says so; with none asked it is not set", "MISSION_CONTROL_REQUIRE_TOKENS: actions" in ov
          and "MISSION_CONTROL_REQUIRE_TOKENS" not in d.overlay(S, inst, t2, mounts, None))

    # Docker drops a loopback resolver from a container's resolv.conf even on the host's network, so systemd-resolved's stub (the tailnet's
    # MagicDNS names, the telemetry hosts) went missing: telemetry could not resolve vm.tail6d0ed4.ts.net (2026-11-24)
    stub = t2 / "stub-resolv.conf"
    stub.write_text("nameserver 127.0.0.53\noptions edns0 trust-ad\nsearch tail6d0ed4.ts.net\n")
    link = t2 / "resolv.conf"
    link.symlink_to(stub)
    rm = d.resolver_mount(link)
    check("a host whose resolver is the loopback stub: Mission Control gets the stub's file as its /etc/resolv.conf, read only",
          rm is not None and f'source: "{stub}"' in rm and "target: /etc/resolv.conf" in rm and "read_only: true" in rm, rm)
    plain = t2 / "plain-resolv.conf"
    plain.write_text("nameserver 192.168.1.1\n")
    check("a host with an ordinary resolver: nothing is mounted (Docker's own copy works)", d.resolver_mount(plain) is None)
    check("no resolv.conf at all: nothing is mounted", d.resolver_mount(t2 / "missing") is None)
    ov_r = d.overlay(S, inst, t2, [*mounts, rm], None)
    check("the overlay carries it under Mission Control's volumes", "target: /etc/resolv.conf" in ov_r.split("mission-control:")[1])
    check("without an installation file Mission Control gets none", "OUTPOST_INSTALLATION" not in d.overlay(S, None, t2, [], None))

    # --- tokens: auto -------------------------------------------------------------------------------------------------------------------
    cs = tmp / "cs"
    cs.mkdir()
    check("tokens auto, no store: none, with the warning and the command that makes one", d.pick_scope("auto", cs)[0] is None and "token create" in d.pick_scope("auto", cs)[1])
    con = sqlite3.connect(cs / "mission-control.sqlite")
    con.execute("CREATE TABLE tokens (id INTEGER PRIMARY KEY, client TEXT, hash TEXT, created_at REAL, revoked_at REAL)")
    con.execute("INSERT INTO tokens (client, hash, created_at, revoked_at) VALUES ('old', 'h', 1, 2)")
    con.commit()
    check("... a store whose only token is revoked: none", d.pick_scope("auto", cs)[0] is None)
    con.execute("INSERT INTO tokens (client, hash, created_at) VALUES ('page', 'h2', 1)")
    con.commit()
    con.close()
    check("... an active token: for actions only (RFC-0024 question 4)", d.pick_scope("auto", cs)[0] == "actions")
    check("... and what is asked for wins", d.pick_scope("all", cs)[0] == "all" and d.pick_scope("off", cs)[0] is None)

    # --- the record, and the rollback ---------------------------------------------------------------------------------------------------
    S2 = {**S, "deploy_state": str(tmp / "rec")}
    check("nothing is recorded to begin with", d.read_state(S2) == {})
    d.write_state(S2, one, one[:12], t1)
    st = d.read_state(S2)
    check("the first deploy records what is current and no previous", st["current"]["sha"] == one and st["previous"] is None)
    d.write_state(S2, two, two[:12], t2)
    d.write_state(S2, two, two[:12], t2)
    st = d.read_state(S2)
    check("the second makes the first the previous, and a redeploy of the same commit does not lose it", st["current"]["sha"] == two and st["previous"]["sha"] == one and len(st["history"]) == 3, st)
    check("the record is by project: another project's is its own", d.read_state({**S2, "project": "other"}) == {})
    calls = []
    real_deploy = d.deploy
    d.deploy = lambda s, sha, dry, browser=True, verb="deploy", one_origin=True: calls.append((sha, dry, verb, one_origin)) or True
    try:
        class A:
            dry_run, no_browser, commit = True, False, None
        ok = d.cmd_rollback(A, S2)
        check("rollback deploys the recorded previous commit", ok and calls == [(one, True, "rollback", False)], calls)
        try:
            d.cmd_rollback(A, {**S2, "project": "nothing-recorded"})
            check("rollback with nothing recorded says so", False)
        except d.DeployError as exc:
            check("rollback with nothing recorded says so, and how to record", "no previous deployment" in str(exc), exc)
        try:
            d.cmd_up(type("A", (), {"commit": None, "dry_run": False, "no_browser": True}), S2)
            check("a deploy with no commit is refused (it names what it deploys)", False)
        except d.DeployError as exc:
            check("a deploy with no commit is refused (it names what it deploys)", "--commit" in str(exc), exc)
    finally:
        d.deploy = real_deploy

    # --- a dry run changes nothing -----------------------------------------------------------------------------------------------------
    real_solo = d.solo_running
    d.solo_running = lambda project, context=None: ["abc"]
    dr = tmp / "dry-state"
    before = (tree_files(dr), tree_files(tmp / "data"), tree_files(tmp / "vs"), tree_files(tmp / "cs"))
    code, out = main_out("up", "--commit", one, "--dry-run", "--no-browser", "--project", "robotics-lab-dry", "--deploy-state", str(dr), "--installation", str(inst_file),
                         "--data", str(tmp / "data"), "--viewer-state", str(tmp / "vs"), "--control-state", str(tmp / "cs"), "--robots-dir", str(tmp / "robots"))
    # `one` is a commit of the temporary repository, not of this one: the dry run must refuse it, naming it
    check("a commit of another repository is not a commit here", code == 2 and "is not a commit" in out, out[-200:])
    here = d.resolve_commit("HEAD")
    code, out = main_out("up", "--commit", here, "--dry-run", "--no-browser", "--project", "robotics-lab-dry", "--deploy-state", str(dr), "--installation", str(inst_file),
                         "--data", str(tmp / "data"), "--viewer-state", str(tmp / "vs"), "--control-state", str(tmp / "cs"), "--robots-dir", str(tmp / "robots"))
    after = (tree_files(dr), tree_files(tmp / "data"), tree_files(tmp / "vs"), tree_files(tmp / "cs"))
    check("a dry run exits 0 and says it changed nothing", code == 0 and "DRY RUN END: nothing was changed." in out, out[-300:])
    check("... it names the project before anything else", out.splitlines()[0] == "project: robotics-lab-dry", out.splitlines()[0])
    check("... it changes no folder: no export, no overlay, no state, no data folder made", before == after and not dr.exists(), (before, after))
    check("... it prints the overlay, the compose commands, the solo project it would take down, and the record it would write",
          "network_mode: host" in out and "docker compose -p robotics-lab-dry" in out and "build" in out and "would: take down the solo project 'observatory' (running now: 1" in out
          and "rollback" in out and f"commit {here}" in out, out[-600:])
    code, out = main_out("record", "--commit", here, "--dry-run", "--deploy-state", str(dr))
    check("record --dry-run changes nothing either", code == 0 and not dr.exists() and "would record" in out, out)

    # --- --context: every docker call runs against the named engine (the X3's staging engine), by the flag and not by the environment ----------
    seen_ctx = []
    d.solo_running = lambda project, context=None: seen_ctx.append(context) or ["abc"]
    base_args = ["--dry-run", "--no-browser", "--project", "robotics-lab-dry", "--deploy-state", str(dr), "--installation", str(inst_file),
                 "--data", str(tmp / "data"), "--viewer-state", str(tmp / "vs"), "--control-state", str(tmp / "cs"), "--robots-dir", "/srv/elsewhere/robots"]
    saved_env = os.environ.pop("DOCKER_CONTEXT", None)
    try:
        code, out = main_out("up", "--commit", here, "--context", "prod", *base_args)
        dock = [ln for ln in out.splitlines() if ln.startswith("  $ ") and "docker" in ln]
        check("--context prod: a dry run exits 0 and prints docker command lines", code == 0 and len(dock) >= 4, out[-300:])
        check("... every one of them is `docker --context prod ...` (compose: `docker --context prod compose -p ...`)",
              all("docker --context prod " in ln for ln in dock) and any("docker --context prod compose -p robotics-lab-dry" in ln for ln in dock), dock)
        check("... including the solo project's `down`, and the solo project is looked for in that context", any(" down" in ln for ln in dock) and seen_ctx == ["prod"], (dock, seen_ctx))
        check("... --robots-dir may be a folder outside the checkout", 'source: "/srv/elsewhere/robots", target: /robots' in out, out[-300:])
        code, out = main_out("up", "--commit", here, *base_args)
        check("no --context: today's command lines, no --context flag", code == 0 and "--context" not in out and "  $ " in out and "docker compose -p robotics-lab-dry" in out, out[-300:])
        os.environ["DOCKER_CONTEXT"] = "default"
        code, out = main_out("up", "--commit", here, "--context", "prod", *base_args)
        check("DOCKER_CONTEXT differing from --context is refused, naming both, before anything is printed about a deploy",
              code == 2 and "DOCKER_CONTEXT" in out and "'default'" in out and "'prod'" in out and "project:" not in out, out)
        os.environ["DOCKER_CONTEXT"] = "prod"
        code, out = main_out("up", "--commit", here, "--context", "prod", *base_args)
        check("DOCKER_CONTEXT equal to --context is accepted", code == 0 and "DRY RUN END" in out, out[-200:])
        code, out = main_out("status", "--context", "other", "--deploy-state", str(dr))
        check("... the refusal holds for every verb (status here)", code == 2 and "DOCKER_CONTEXT" in out, out)
    finally:
        os.environ.pop("DOCKER_CONTEXT", None)
        if saved_env is not None:
            os.environ["DOCKER_CONTEXT"] = saved_env

    argvs = []
    real_run = d.subprocess.run
    d.subprocess.run = lambda cmd, **kw: argvs.append(list(cmd)) or subprocess.CompletedProcess(cmd, 0, "", "")
    try:
        d.solo_running = real_solo
        d.solo_running("p", "prod")
        d.solo_running("p")
        d.cmd_status(type("A", (), {}), {**S2, "context": "prod"})
        d.cmd_status(type("A", (), {}), {**S2, "context": None})
    finally:
        d.subprocess.run = real_run
    docker_argvs = [a_ for a_ in argvs if a_[0] == "docker"]
    check("solo_running and status call `docker --context prod ps` with the flag, and plain `docker ps` with none",
          [a_[:4] for a_ in docker_argvs] == [["docker", "--context", "prod", "ps"], ["docker", "ps", "-q", "--filter"], ["docker", "--context", "prod", "ps"], ["docker", "ps", "--filter",
                                                                                                                                                         "label=com.docker.compose.project=robotics-lab-test"]], docker_argvs)

    # --- the smoke without the browser needs no uv, no Observatory environment: only the standard library ------------------------------------
    calls = []
    d.subprocess.run = lambda cmd, **kw: calls.append(list(cmd)) or subprocess.CompletedProcess(cmd, 0, "", "")
    real_get = d._get
    d._get = lambda url, timeout=10.0: (200, json.dumps({"ok": True, "service": "mission-control", "required": False}).encode())
    try:
        with contextlib.redirect_stdout(io.StringIO()):
            ok_nb = d.smoke(S, browser=False)
        calls_nb = list(calls)
        with contextlib.redirect_stdout(io.StringIO()):
            d.smoke(S, browser=True)
    finally:
        d.subprocess.run, d._get = real_run, real_get
    check("smoke --no-browser runs no subprocess at all (no uv, no Observatory venv), and passes on healthy answers", ok_nb and calls_nb == [], calls_nb)
    check("... and the browser smoke is the one that runs uv", [c_[0] for c_ in calls] == ["uv"], calls)

    # --- the state the containers migrate: copied before the new ones start, put back by a rollback ---------------------------------------------------
    # (a found-in-production defect: `up` let Mission Control migrate its sqlite from schema 6 to 7 and kept no copy, so a rollback was impossible)
    def make_db(path: Path, version: int, rows: list) -> sqlite3.Connection:
        path.parent.mkdir(parents=True, exist_ok=True)
        con = sqlite3.connect(path)
        con.execute("pragma journal_mode = wal")
        con.execute("pragma wal_autocheckpoint = 0")        # what was written stays in the -wal file: a file copy of the .sqlite alone would miss it
        con.execute("create table if not exists t (v text)")
        con.executemany("insert into t values (?)", [(r,) for r in rows])
        con.execute(f"pragma user_version = {version}")
        con.commit()
        return con

    def read_db(path: Path) -> tuple:
        con = sqlite3.connect(path)
        try:
            return con.execute("pragma user_version").fetchone()[0], [r[0] for r in con.execute("select v from t order by rowid")]
        finally:
            con.close()

    S3 = {**S, "deploy_state": str(tmp / "mig-deploy"), "control_state": str(tmp / "mig-cs"), "index_dir": str(tmp / "mig-vs"), "data": str(tmp / "mig-data"), "project": "mig"}
    cs_db, ix_db = Path(S3["control_state"]) / "mission-control.sqlite", Path(S3["index_dir"]) / "index.sqlite"
    live_cs, live_ix = make_db(cs_db, 6, ["goal-a", "token-a"]), make_db(ix_db, 1, ["run-a"])
    snap = d.snapshot_state(S3, one)
    check("a snapshot copies Mission Control's sqlite and the Observatory's index, under the commit that wrote them", sorted(snap["files"]) == ["index.sqlite", "mission-control.sqlite"]
          and read_db(d.backup_dir(S3, one) / "mission-control.sqlite") == (6, ["goal-a", "token-a"]) and read_db(d.backup_dir(S3, one) / "index.sqlite") == (1, ["run-a"]), snap)
    check("... consistent while the old container still has the file open: what sits in its -wal file is in the copy, and the copy has no -wal of its own",
          (Path(S3["control_state"]) / "mission-control.sqlite-wal").stat().st_size > 0 and not list(d.backup_dir(S3, one).glob("*-wal")), list(d.backup_dir(S3, one).iterdir()))
    check("a state folder with no sqlite yet is nothing to copy, and no error", d.snapshot_state({**S3, "control_state": str(tmp / "no-cs"), "index_dir": str(tmp / "no-vs")}, one)["files"] == [])
    # the profile store (<installation state>/profiles) is copied beside the sqlite, and never put back by a rollback (the operator, 2026-12-16: copy, no restore)
    store = tmp / "state" / "profiles"
    (store / "duck").mkdir(parents=True, exist_ok=True)
    (store / "duck" / "1.json").write_text('{"v": 1}')
    (store / "duck" / "current").write_text("1\n")
    snap_p = d.snapshot_state(S3, one, profiles=store)
    check("a snapshot copies the profile store too, under the same commit, and says so in its manifest",
          (d.backup_dir(S3, one) / "profiles" / "duck" / "1.json").read_text() == '{"v": 1}' and (d.backup_dir(S3, one) / "profiles" / "duck" / "current").read_text() == "1\n"
          and "profiles" in snap_p["files"], snap_p)
    check("... with no profile store (none yet, or no installation) there is nothing to copy, and no error", "profiles" not in d.snapshot_state(S3, one, profiles=tmp / "no-store")["files"]
          and "profiles" not in d.snapshot_state(S3, one)["files"])
    snap_p = d.snapshot_state(S3, one, profiles=store)
    (store / "duck" / "2.json").write_text('{"v": 2}')
    (store / "duck" / "1.json").unlink()
    check("... and a restore never touches the store: the live store is as the operator left it", d.restore_state(S3, one) is not None and (store / "duck" / "2.json").is_file()
          and not (store / "duck" / "1.json").exists())
    (store / "duck" / "1.json").write_text('{"v": 1}')
    (store / "duck" / "2.json").unlink()
    live_cs.close(), live_ix.close()

    order, real_run2, real_smoke, real_export, real_solo2 = [], d.run, d.smoke, d.export_tree, d.solo_running
    migrated, migrating = [], [True]

    def fake_run(cmd, env=None, check=True, capture=False, cwd=None):
        verb = next((w for w in ("config", "build", "stop", "up") if w in cmd), "?")
        order.append(verb)
        if verb == "up" and migrating[0]:       # the new Mission Control migrates its store, and takes a write (the older one a rollback starts does not)
            con = sqlite3.connect(cs_db)
            migrated.append(read_db(d.backup_dir(S3, one) / "mission-control.sqlite") if (d.backup_dir(S3, one) / "mission-control.sqlite").is_file() else None)
            con.execute("insert into t values ('written-after-the-deploy')")
            con.execute("pragma user_version = 7")
            con.commit()
            con.close()
        return subprocess.CompletedProcess(cmd, 0, "", "")

    d.run, d.smoke, d.solo_running = fake_run, lambda *a_, **k_: True, lambda *a_, **k_: []
    d.export_tree = lambda s_, sha_, repo_=None: d.tree_of(s_, sha_)
    try:
        shutil.rmtree(d.backup_dir(S3, one))
        d.write_state(S3, one, one[:12], d.tree_of(S3, one))
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            d.deploy(S3, two, False, browser=False)
        check("`up` copies the state before the new containers start: the copy (schema 6) was there when `up` ran, and the new store is schema 7",
              migrated == [(6, ["goal-a", "token-a"])] and order.index("build") < order.index("up") and read_db(cs_db)[0] == 7, (migrated, order))
        check("... the copy is of the commit that was running (the one the rollback returns to), and says so", f"{one[:12]}" in out.getvalue() and "copied" in out.getvalue(), out.getvalue()[-500:])
        check("... and so is the profile store's: the deploy copied it before the containers started",
              (d.backup_dir(S3, one) / "profiles" / "duck" / "1.json").is_file() and "profile store" in out.getvalue(), out.getvalue()[-600:])

        order.clear()
        migrating[0] = False
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            ok_rb = d.cmd_rollback(type("A", (), {"dry_run": False, "no_browser": True, "commit": None}), S3)
        text = out.getvalue()
        check("rollback puts back the copy of the commit it returns to: schema 6, and nothing written since", ok_rb and read_db(cs_db) == (6, ["goal-a", "token-a"]) and not Path(str(cs_db) + "-wal").exists(), read_db(cs_db))
        check("... with the containers stopped first, before the old ones start", "stop" in order and order.index("stop") < order.index("up"), order)
        check("... it tells the operator what is dropped (what was written since the copy, the copy's time), and where the state it replaced is kept",
              "dropped" in text and "written since" in text and "restored" in text and str(d.backup_dir(S3, two)) in text, text[-900:])
        check("... and keeps the replaced state (schema 7, with the write) under the commit that wrote it, so the rollback loses nothing for good",
              read_db(d.backup_dir(S3, two) / "mission-control.sqlite") == (7, ["goal-a", "token-a", "written-after-the-deploy"]))

        shutil.rmtree(d.backup_dir(S3, one))
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            d.write_state(S3, two, two[:12], d.tree_of(S3, two))
            d.deploy(S3, one, False, browser=False, verb="rollback", one_origin=False)
        check("a rollback to a commit with no copy says so, and does not touch the state", "no copy of the state" in out.getvalue() and "WARNING" in out.getvalue(), out.getvalue()[-500:])

        dry_before = tree_files(Path(S3["deploy_state"]))
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            d.deploy({**S3, "project": "mig"}, two, True, browser=False, verb="rollback", one_origin=False)
        check("a dry run says it would copy and restore, and copies nothing", "would: copy" in out.getvalue() and tree_files(Path(S3["deploy_state"])) == dry_before, out.getvalue()[-600:])
        check("... and names the profile store it would copy, and that a rollback does not restore it", f"the profile store {store}" in out.getvalue() and "does not restore" in out.getvalue(),
              out.getvalue()[-900:])
    finally:
        d.run, d.smoke, d.export_tree, d.solo_running = real_run2, real_smoke, real_export, real_solo2

    # --- the stack's defaults are the deployed one's ---------------------------------------------------------------------------------------
    check("the defaults are the deployed stack's: project robotics-lab, the Observatory on 8070, Mission Control on 8060, loopback",
          d.DEFAULTS["project"] == "robotics-lab" and d.DEFAULTS["viewer_port"] == 8070 and d.DEFAULTS["control_port"] == 8060)
    # --- the folders are the installation's layout (ADR-0043): given, named, defaulted under `data`, or refused -----------------------------------------------
    ns = d.parser().parse_args(["status", "--installation", str(tmp / "lay.json")])
    (tmp / "lay.json").write_text(json.dumps({"installation": 1, "data": str(tmp / "lay-data"), "index": str(tmp / "lay-old/miniview/index.sqlite")}))
    L = d.settings_of(ns)
    check("a folder not given is the installation's layout: data, the index's own folder, and Mission Control's and the deploy's under <data>/state",
          (L["data"], L["index_dir"], L["control_state"], L["deploy_state"]) == (str(tmp / "lay-data"), str(tmp / "lay-old/miniview"), str(tmp / "lay-data/state/control"),
                                                                                 str(tmp / "lay-data/state/deploy")), dict(L))
    L = d.settings_of(d.parser().parse_args(["status", "--installation", str(tmp / "lay.json"), "--viewer-state", "/v", "--data", "/dd"]))
    check("a folder given wins; --viewer-state is the old name of --index-dir", (L["index_dir"], L["data"]) == ("/v", "/dd"), dict(L))
    (tmp / "bare.json").write_text(json.dumps({"installation": 1}))
    B = d.settings_of(d.parser().parse_args(["status", "--installation", str(tmp / "bare.json")]))
    check("an installation naming no `data`: a command that uses no folder is untouched", B["project"] == "robotics-lab" and B.get("context") is None)
    try:
        B["deploy_state"]
        check("... and the folder it needs is refused, naming the flag", False)
    except d.DeployError as exc:
        check("... and the folder it needs is refused, naming the flag and the key", "--deploy-state" in str(exc) and "`data`" in str(exc), str(exc))
    (tmp / "state" / "deploy").mkdir(parents=True)
    M = d.settings_of(d.parser().parse_args(["status", "--installation", str(tmp / "lay.json")]))
    try:
        M["deploy_state"]
        check("an old default beside the data folder, the new absent: refused", False)
    except d.DeployError as exc:
        check("an old default beside the data folder, the new absent: refused naming both and the guide, and a flag still wins",
              str(tmp / "state/deploy") in str(exc) and "migrate-the-layout.md" in str(exc)
              and d.settings_of(d.parser().parse_args(["status", "--installation", str(tmp / "lay.json"), "--deploy-state", "/x"]))["deploy_state"] == "/x", str(exc))
    check("no machine's path is written in the script or the compose files", "/work/robotics-lab" not in (Path(d.__file__)).read_text()
          and all("/work/robotics-lab" not in (d.REPO / f).read_text() for f in ("apps/observatory/compose.yml", "apps/mission-control/compose.yml")))

print("test_deploy", "FAIL: " + ", ".join(failures) if failures else "PASS")
sys.exit(1 if failures else 0)
