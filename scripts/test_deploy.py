"""Self-test of scripts/deploy.py (phase 5 item 4c, units C2 and C3), with no Docker: a deploy names its commit and builds that commit's files, not the
working tree's; the overlay holds what the installation file asks of Mission Control's container and nothing of the runs (RFC-0024 question 5); a gate's
socket is mounted without handing the container the robot's own sockets; the Workshop is the third service (its mounts, the Observatory's /workshop/ settings and host names, the smoke's checks of it); the record of what is deployed feeds the rollback; a dry run changes nothing.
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
                      "apps/workshop/Dockerfile": "FROM w\n", "sensors/README.md": "shared catalog\n", "lessons/README.md": "lessons\n", "libs/web/tokens.css": "one\n", "docs/big.md": "not built\n"}.items():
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
    check("... the Workshop's image reads apps/workshop, the shared catalog's sensors/ and lessons/, so all three are exported", (t1 / "apps/workshop/Dockerfile").is_file() and (t1 / "sensors/README.md").is_file() and (t1 / "lessons/README.md").is_file()
          and {"apps/workshop", "sensors", "lessons"} <= set(d.ARCHIVE), d.ARCHIVE)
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
    (tmp / "catalog" / "sensors").mkdir(parents=True)
    inst_file.write_text(json.dumps({"installation": 1, "data": str(tmp / "data"), "index": str(tmp / "idx.sqlite"), "observatory": "http://127.0.0.1:18070", "catalog": str(tmp / "catalog"),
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

    # --- the Workshop (RFC-0042 and ADR-0038 as amended 2026-12-21: "We should by default start all 3 apps") ------------------------------------------
    X3 = "omarchy.tail6d0ed4.ts.net:8445"       # the X3's Observatory, reached by `tailscale serve` (https://omarchy.tail6d0ed4.ts.net:8445 -> http://127.0.0.1:8070)
    cat_dir, other_cat, units_dir = tmp / "catalog", tmp / "other-catalog", tmp / "units-elsewhere"
    for f_ in (other_cat / "sensors", units_dir):
        f_.mkdir(parents=True)
    w_file = tmp / "w-installation.json"
    w_doc = {"installation": 1, "data": str(tmp / "data"), "observatory": f"https://{X3}", "state": str(state), "units": str(units_dir / "units.json"), "catalog": str(cat_dir),
             "catalogs": [str(other_cat), str(tmp / "missing-catalog")],
             "readers": {"cam": {"control": 18100, "recordings": 18101}}}
    w_file.write_text(json.dumps(w_doc))
    winst = d.inst_mod.load(w_file)
    wstate = tmp / "data" / "state" / "workshop"
    wm, wn, wst, wcat, wwhy = d.workshop_mounts(winst, create=False)
    wt = "\n".join(wm)
    wro = {p_: f'source: "{p_}", target: "{p_}", read_only: true' in wt for p_ in (w_file, units_dir, cat_dir, other_cat, wstate)}
    check("the Workshop gets the installation file (read only), its state folder (layout.workshop, read write), the folder of a units file outside it (read write), the private catalog "
          "(read write) and each catalog of `catalogs` (read only), at the same paths",
          all(f'source: "{p_}", target: "{p_}"' in wt for p_ in (w_file, wstate, units_dir, cat_dir, other_cat)) and wro[w_file] and wro[other_cat]
          and not wro[wstate] and not wro[units_dir] and not wro[cat_dir] and wst == wstate and wcat == cat_dir, wm)
    check("... no data folder (so no runs folder: it reads runs through the Observatory), no robot's folder, no socket", str(tmp / "data") not in wt.replace(str(wstate), "")
          and "duck" not in wt and ".sock" not in wt, wt)
    stale_file = tmp / "w-old-recordings.json"
    stale_file.write_text(json.dumps({**w_doc, "recordings": str(tmp / "recordings")}))
    try:
        d.inst_mod.load(stale_file)
        said = "accepted"
    except d.inst_mod.InstallationError as exc:
        said = str(exc)
    check("an installation file that still has the top-level `recordings` is refused for the deploy as for every app, saying to delete the line (RFC-0042 A6)", "Delete the line" in said, said)
    check("... a catalog folder that is not there is not mounted and is said; a look makes no folder", str(tmp / "missing-catalog") not in wt and any("catalogs[1]" in n_ and "not there" in n_ for n_ in wn)
          and not wstate.exists(), wn)
    d.workshop_mounts(winst, create=True)
    check("... and at the deploy the state folder is made (a bind mount's source must be there)", wstate.is_dir())
    wm2, _, _, _, _ = d.workshop_mounts(d.inst_mod.parse({"installation": 1, "data": str(tmp / "data"), "state": str(state), "catalog": str(cat_dir)}, tmp / "w2.json"), create=False)
    check("a units file inside the state folder (or none named) adds no mount of its own: the file, the state folder and the catalog only", len(wm2) == 3, wm2)
    try:
        d.workshop_mounts(d.inst_mod.parse({"installation": 1, "catalog": str(cat_dir)}, tmp / "w3.json"), create=False)
        check("no `data`: the Workshop's state folder is refused, naming the key", False)
    except d.DeployError as exc:
        check("no `data`: the Workshop's state folder is refused, naming the key", "`data`" in str(exc), exc)

    # the private catalog: the installation's `catalog`, else the Workshop's own default, worked out on the host and refused when it is not a folder here
    real_default = d.default_private_folder
    nocat = d.inst_mod.parse({"installation": 1, "data": str(tmp / "data")}, tmp / "w4.json")
    d.default_private_folder = lambda: tmp / "no-such-documents" / "Outpost" / "catalog"
    try:
        d.workshop_mounts(nocat, create=False)
        check("no `catalog` and the Workshop's default is not a folder on this machine: refused", False)
    except d.DeployError as exc:
        check("no `catalog` and the Workshop's default is not a folder on this machine: refused, saying where and what to do (start the Workshop once, or name `catalog`)",
              str(tmp / "no-such-documents" / "Outpost" / "catalog") in str(exc) and "start the Workshop once" in str(exc) and "name `catalog`" in str(exc), exc)
    (tmp / "docs-home" / "Outpost" / "catalog").mkdir(parents=True)
    d.default_private_folder = lambda: tmp / "docs-home" / "Outpost" / "catalog"
    try:
        _, _, _, dcat, dwhy = d.workshop_mounts(nocat, create=False)
        check("no `catalog`, the default is a folder here: it is the private catalog, and the reason says so", dcat == tmp / "docs-home" / "Outpost" / "catalog" and "default" in dwhy, (dcat, dwhy))
        check("... a named `catalog` wins over the default", d.private_catalog(winst) == (cat_dir, "the installation's `catalog`"))
    finally:
        d.default_private_folder = real_default
    import outpost_workshop.catalogs as wcatalogs
    check("the default is the Workshop's own function, not a copy that can drift (outpost_workshop.catalogs.default_private_folder)", real_default is wcatalogs.default_private_folder
          and real_default("Linux", env={"XDG_DOCUMENTS_DIR": "/docs"}, home="/h", xdg_user_dir=lambda: None) == Path("/docs/Outpost/catalog"))

    # the gateway's key file (RFC-0055): mounted alone, read only; refused unless it is there, 0600 or stricter, and the deploying user's. Never read.
    gdir = tmp / "gw"
    gdir.mkdir()
    gkey, gother = gdir / "litellm.env", gdir / "language-litellm.env"
    for f_ in (gkey, gother):
        f_.write_text("LITELLM_API_KEY=not-a-real-key\n")
        f_.chmod(0o600)
    gw = {"base_url": "https://llm.example/v1", "key_file": str(gkey), "aliases": {"robot-vlm": "xy1000"}}

    def gw_inst(**over):
        return d.inst_mod.parse({**w_doc, "gateway": {**gw, **over}}, w_file)
    gm, _, _, _, _ = d.workshop_mounts(gw_inst(), create=False)
    gt = "\n".join(gm)
    check("with a `gateway` the Workshop also gets the key file, at the same path, read only, a bind that makes no host path",
          f'source: "{gkey}", target: "{gkey}", read_only: true, bind: {{create_host_path: false}}' in gt, gm)
    check("... the file, not its folder (the folder holds other keys)", f'source: "{gdir}"' not in gt and str(gother) not in gt, gt)
    check("... and the rest of the mounts are unchanged", gm[:-1] == wm, gm)
    check("without a `gateway` the Workshop's mounts have no key file, and the installation has none", winst.gateway is None and "litellm" not in wt and len(wm) == 5, wm)
    ov_gw = d.overlay(S, winst, t2, mounts, None, gm, [X3], cat_dir)
    ov_no = d.overlay(S, winst, t2, mounts, None, wm, [X3], cat_dir)
    check("the overlay without a gateway has no key mount line, and the overlay with one is the same plus that single line", ov_no.count(gm[-1]) == 0 and ov_gw.count(gm[-1]) == 1
          and ov_gw.replace(gm[-1] + "\n", "") == ov_no)
    check("the overlay with a gateway differs from the one without by exactly the key's mount line", [l for l in ov_gw.splitlines() if l not in ov_no.splitlines()] == [gm[-1]]
          and [l for l in ov_no.splitlines() if l not in ov_gw.splitlines()] == [], gm[-1])
    check("the key's content is not in the mounts or the overlay", "not-a-real-key" not in gt + ov_gw)

    def gw_refused(what, inst_):
        try:
            d.workshop_mounts(inst_, create=False)
            return what + " accepted"
        except d.DeployError as exc:
            return str(exc)
    msg = gw_refused("missing", gw_inst(key_file=str(gdir / "absent.env")))
    check("a key file that is not there is refused with a DeployError naming it", "absent.env" in msg and "cannot be opened" in msg, msg)
    loose = gdir / "loose.env"
    loose.write_text("LITELLM_API_KEY=not-a-real-key\n")
    loose.chmod(0o644)
    msg = gw_refused("0644", gw_inst(key_file=str(loose)))
    check("a 0644 key file is refused, saying the mode", "0644" in msg and "chmod 600" in msg and "not-a-real-key" not in msg, msg)
    stricter = gdir / "strict.env"
    stricter.write_text("LITELLM_API_KEY=not-a-real-key\n")
    stricter.chmod(0o400)
    check("a 0400 key file (stricter) is accepted", f'source: "{stricter}"' in "\n".join(d.workshop_mounts(gw_inst(key_file=str(stricter)), create=False)[0]))
    real_geteuid = d.os.geteuid
    d.os.geteuid = lambda: real_geteuid() + 1
    try:
        msg = gw_refused("wrong owner", gw_inst())
    finally:
        d.os.geteuid = real_geteuid
    check("a key file the deploying user does not own is refused", "not owned by the deploying user" in msg, msg)
    link = gdir / "link.env"
    link.symlink_to(gkey)
    msg = gw_refused("symlink", gw_inst(key_file=str(link)))
    check("a symlink as the key file is refused (the Workshop's own check refuses it)", "link.env" in msg, msg)

    ovw = d.overlay({**S, "viewer_port": 18070, "control_port": 18060, "workshop_port": 18075, "robots_dir": "/r"}, winst, t2, mounts, None, wm, [X3], cat_dir)
    wsec = ovw.split("  workshop:")[1]
    check("all three containers share the host's network and publish no port", ovw.count("network_mode: host") == 3 and ovw.count("ports: !reset []") == 3)
    check("the Workshop's command serves its port on loopback (its default host) and is given the private catalog explicitly, so the container never works one out",
          f'command: ["outpost-workshop", "serve", "--port", "18075", "--catalog", {json.dumps(str(cat_dir))}]' in wsec and "--host" not in wsec and "0.0.0.0" not in ovw, wsec[:300])
    check("it reads the installation by its path, with HOME set", f'OUTPOST_INSTALLATION: "{w_file}"' in wsec and "HOME:" in wsec)
    check("its health check is /api/v1/catalogs on its port (it has no health route)", "127.0.0.1:18075/api/v1/catalogs" in wsec and "18075/api/v1/health" not in ovw)
    check("its mounts are the Workshop's, under its volumes", all(f'source: "{p_}"' in wsec for p_ in (w_file, wstate, units_dir, cat_dir, other_cat)) and "/robots" not in wsec)
    check("the Observatory is told where the Workshop is and which host:port names it answers to besides loopback (OBSERVATORY_WORKSHOP, OBSERVATORY_HOSTS)",
          'OBSERVATORY_WORKSHOP: "http://127.0.0.1:18075"' in ovw and f'OBSERVATORY_HOSTS: "{X3}"' in ovw.split("  mission-control:")[0])
    check("several names are comma-separated; none is the empty string", 'OBSERVATORY_HOSTS: "a:1,b:2"' in d.overlay(S, winst, t2, [], None, wm, ["a:1", "b:2"], cat_dir)
          and 'OBSERVATORY_HOSTS: ""' in d.overlay(S, winst, t2, [], None, wm, [], cat_dir))
    check("no Workshop (a commit before it): no service, no OBSERVATORY_WORKSHOP, no OBSERVATORY_HOSTS", all(w_ not in d.overlay(S, winst, t2, mounts, None) for w_ in ("workshop", "OBSERVATORY_HOSTS")))
    # the user: Mission Control's service gets the operator's UID and GID from the compose environment the deploy sets (its compose file's `user:`); the Workshop's does the same,
    # so the private catalog (a git checkout, written to) keeps the operator's ownership
    cw = d.Compose(S, t2, None, "tag12", None, {"WORKSHOP_STATE_DIR": str(wstate), "WORKSHOP_CATALOG_DIR": str(cat_dir)})
    wcompose = (d.REPO / "apps/workshop/compose.yml").read_text()
    check("the Workshop runs as the operator's UID and GID, as Mission Control does: the deploy sets WORKSHOP_UID and WORKSHOP_GID, which the Workshop's compose `user:` reads",
          cw.env["WORKSHOP_UID"] == str(os.getuid()) and cw.env["WORKSHOP_GID"] == str(os.getgid()) and 'user: "${WORKSHOP_UID' in wcompose and "${WORKSHOP_GID" in wcompose
          and cw.env["MISSION_CONTROL_UID"] == cw.env["WORKSHOP_UID"], cw.env)
    check("... and it is given its port, its image tag and its two folders", cw.env["WORKSHOP_PORT"] == "8075" and cw.env["WORKSHOP_IMAGE_TAG"] == "tag12" and cw.env["WORKSHOP_STATE_DIR"] == str(wstate)
          and cw.env["WORKSHOP_CATALOG_DIR"] == str(cat_dir))
    check("the files of the stack: the root compose file includes the Workshop's, which is on the host's network (it serves loopback only), and the image holds libs/web and sensors/",
          "apps/workshop/compose.yml" in (d.REPO / "compose.yml").read_text() and "network_mode: host" in wcompose
          and all(x_ in (d.REPO / "apps/workshop/Dockerfile").read_text() for x_ in ("COPY libs/web ./libs/web", "COPY sensors ./sensors", "COPY libs/runfile/src")))

    # --- the host names: `--host-name NAME:PORT`, validated; the installation's `observatory` URL's netloc; loopback is always answered and not listed ------------------------
    for good in ("omarchy.tail6d0ed4.ts.net:8445", "10.0.0.5:8070", "a:1", "X3.Local:65535"):
        check(f"--host-name {good} is accepted", d.host_name(good) == good.lower())
    for bad in ("omarchy.tail6d0ed4.ts.net", "x:0", "x:65536", "x y:80", ":80", "https://x:80", "x:80/", "x:", "-x:80", "x:8o"):
        try:
            d.host_name(bad)
            check(f"--host-name {bad!r} is refused", False)
        except d.argparse.ArgumentTypeError as exc:
            check(f"--host-name {bad!r} is refused", "NAME:PORT" in str(exc), exc)
    err = io.StringIO()
    with contextlib.redirect_stderr(err):
        try:
            d.parser().parse_args(["up", "--commit", "x", "--host-name", "nope"])
            exited = None
        except SystemExit as exc:
            exited = exc.code
    check("... on the command line: exit 2, naming the value and the form", exited == 2 and "'nope'" in err.getvalue() and "NAME:PORT" in err.getvalue(), err.getvalue()[-200:])
    ns = d.parser().parse_args(["up", "--commit", "x", "--host-name", "a:1", "--host-name", X3, "--workshop-port", "8175"])
    SH = d.settings_of(ns)
    check("--host-name repeats, --workshop-port sets the port (default 8075)", SH["host_names"] == ["a:1", X3] and SH["workshop_port"] == 8175
          and d.settings_of(d.parser().parse_args(["status"]))["workshop_port"] == 8075 and d.settings_of(d.parser().parse_args(["status"]))["host_names"] == [])
    check("the hosts are the installation's `observatory` netloc, then each --host-name, once each; loopback names (on the Observatory's port) are not listed",
          d.hosts_of(SH, winst) == [X3, "a:1"] and d.hosts_of({**S, "host_names": ["127.0.0.1:8070", "localhost:8070", "b:2", "b:2"]}, None) == ["b:2"]
          and d.hosts_of(S, d.inst_mod.parse({"installation": 1, "observatory": "http://127.0.0.1:8070"}, tmp / "w5.json")) == [], d.hosts_of(SH, winst))
    check("... and what the state recorded is added (a rollback, a smoke)", d.hosts_of({**S, "host_names": []}, None, ["r:3", "r:3"]) == ["r:3"])

    # the record: the hosts, or "none"; `record` keeps them; a deploy with no Workshop drops them
    S5 = {**S, "deploy_state": str(tmp / "rec-hosts")}
    check("the hosts are recorded with the deploy, as a list; none is recorded as \"none\"", d.write_state(S5, one, one[:12], t1, hosts=[X3])["hosts"] == [X3]
          and d.write_state(S5, two, two[:12], t2, hosts=[])["hosts"] == "none" and d.read_state(S5)["hosts"] == "none")
    check("... `record` (no hosts given) keeps what is recorded; a deploy without a Workshop (hosts None) drops it", d.write_state(S5, one, "local", t1, hosts=[X3]) and d.write_state(S5, two, "local", t2)["hosts"] == [X3]
          and "hosts" not in d.write_state(S5, one, one[:12], t1, hosts=None))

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
    dry_args = ["--no-browser", "--project", "robotics-lab-dry", "--deploy-state", str(dr), "--data", str(tmp / "data"), "--viewer-state", str(tmp / "vs"),
                "--control-state", str(tmp / "cs"), "--robots-dir", str(tmp / "robots")]
    for what, mode, expect in (("ok", 0o600, None), ("loose", 0o644, "0644"), ("absent", None, "cannot be opened")):
        kf = tmp / f"dry-key-{what}.env"
        if mode is not None:
            kf.write_text("LITELLM_API_KEY=not-a-real-key\n")
            kf.chmod(mode)
        gi = tmp / f"dry-gw-{what}.json"
        gi.write_text(json.dumps({**w_doc, "gateway": {**gw, "key_file": str(kf)}}))
        code, out = main_out("up", "--commit", here, "--dry-run", "--installation", str(gi), *dry_args)
        if expect is None:
            check("a dry run with a gateway whose key file is right prints the key's mount in the overlay and not the key",
                  code == 0 and f'source: "{kf}", target: "{kf}", read_only: true' in out and "not-a-real-key" not in out, out[-300:])
        else:
            check(f"a dry run refuses a gateway key file that is {what} (exit 2, the reason named)", code == 2 and expect in out and "DRY RUN END" not in out, out[-300:])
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


    # --- the dry run and the Workshop: which catalog, which names, the warning; the refusal ----------------------------------------------------------------
    wargs = ["--dry-run", "--no-browser", "--project", "robotics-lab-dry", "--deploy-state", str(dr), "--data", str(tmp / "data"), "--viewer-state", str(tmp / "vs"),
             "--control-state", str(tmp / "cs"), "--robots-dir", str(tmp / "robots")]
    code, out = main_out("up", "--commit", here, *wargs, "--installation", str(w_file), "--host-name", "extra.example:9000")
    check("a dry run prints the Workshop, its folders, the catalog and why, and every host name /workshop/ answers to (the loopback ones and the listed ones)",
          code == 0 and "the Workshop 127.0.0.1:8075" in out and f"Host: 127.0.0.1:8070, localhost:8070, {X3}, extra.example:9000" in out and f"private catalog {cat_dir} (the installation's `catalog`)" in out
          and f"workshop state {wstate}" in out and "WARNING" not in out.replace("WARNING: no token", ""), out[:900])
    check("... the overlay it prints has the third service and the Observatory's two settings", "  workshop:" in out and f'OBSERVATORY_HOSTS: "{X3},extra.example:9000"' in out
          and 'OBSERVATORY_WORKSHOP: "http://127.0.0.1:8075"' in out and f'"--catalog", "{cat_dir}"' in out and not dr.exists(), out[-1500:])
    nohost = tmp / "nohost.json"
    nohost.write_text(json.dumps({"installation": 1, "data": str(tmp / "data"), "catalog": str(cat_dir)}))
    code, out = main_out("up", "--commit", here, *wargs, "--installation", str(nohost))
    check("no name beyond loopback: the dry run WARNS (does not refuse) that /workshop/ answers only at 127.0.0.1 and localhost", code == 0 and "WARNING no host name beyond loopback" in out
          and "127.0.0.1:8070 and localhost:8070" in out and "--host-name NAME:PORT" in out and 'OBSERVATORY_HOSTS: ""' in out, out[:900])
    code, out = main_out("up", "--commit", here, *wargs, "--installation", str(nohost), "--host-name", X3)
    check("... and not once a name is given", code == 0 and "WARNING no host name" not in out and f"recorded as {X3}" in out, out[:900])
    nocat = tmp / "nocat.json"
    nocat.write_text(json.dumps({"installation": 1, "data": str(tmp / "data")}))
    d.default_private_folder = lambda: tmp / "no-such-documents" / "Outpost" / "catalog"
    try:
        code, out = main_out("up", "--commit", here, *wargs, "--installation", str(nocat))
        check("no `catalog` and no default folder here: the dry run refuses, exit 2, before it prints a plan", code == 2 and "start the Workshop once" in out and "name `catalog`" in out
              and "DRY RUN" not in out, out[-400:])
        d.default_private_folder = lambda: tmp / "docs-home" / "Outpost" / "catalog"
        code, out = main_out("up", "--commit", here, *wargs, "--installation", str(nocat))
        check("no `catalog`, the Workshop's default is a folder here: it is used and the dry run says it is the default, and passes it as --catalog",
              code == 0 and f"private catalog {tmp / 'docs-home' / 'Outpost' / 'catalog'} (the Workshop's default (the installation names no `catalog`))" in out
              and f'"--catalog", "{tmp / "docs-home" / "Outpost" / "catalog"}"' in out, out[:900])
    finally:
        d.default_private_folder = real_default

    # a rollback reuses the recorded names, and leaves the Workshop out for a commit that has none
    S6 = {**S, "deploy_state": str(tmp / "rb-hosts"), "installation": str(nohost), "project": "rb", "host_names": []}
    d.write_state(S6, one, one[:12], t1, hosts=["old.example:7"])
    d.write_state(S6, two, two[:12], t2, hosts=["old.example:7"])
    real_has = d.tree_has_workshop
    try:
        d.tree_has_workshop = lambda sha, repo=d.REPO: True
        out_ = io.StringIO()
        with contextlib.redirect_stdout(out_):
            d.deploy(S6, here, True, browser=False, verb="rollback", one_origin=False)
        check("a rollback to a commit with the Workshop reuses the names recorded by the deploy", 'OBSERVATORY_HOSTS: "old.example:7"' in out_.getvalue() and "Host: 127.0.0.1:8070, localhost:8070, old.example:7" in out_.getvalue(),
              out_.getvalue()[:700])
        d.tree_has_workshop = lambda sha, repo=d.REPO: False
        out_ = io.StringIO()
        with contextlib.redirect_stdout(out_):
            d.deploy(S6, here, True, browser=False, verb="rollback", one_origin=False)
        o_ = out_.getvalue()
        check("... to a commit before it, the overlay and the smoke leave the Workshop out (the commit's compose files have no such service), and no catalog is asked for",
              "this commit has no Workshop" in o_ and "  workshop:" not in o_ and "OBSERVATORY_WORKSHOP" not in o_ and "/workshop/ through the Observatory" not in o_, o_[:700])
    finally:
        d.tree_has_workshop = real_has
    (repo / "apps/workshop/compose.yml").write_text("name: workshop\n")
    sh("git", "add", "apps/workshop/compose.yml", cwd=repo)
    sh("git", "-c", "user.name=t", "-c", "user.email=t@t", "commit", "-qm", "workshop", cwd=repo)
    check("tree_has_workshop asks git whether the commit has the Workshop's compose file", d.tree_has_workshop(one, repo=repo) is False and d.tree_has_workshop("HEAD", repo=repo) is True)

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
    real_smoke_fn = d.smoke

    # --- the smoke's Workshop checks, against a stand-in Observatory that answers /workshop/ by the Host it is sent, as the real one does ----------------------------------
    own_names = {X3}

    class Standin(http.server.BaseHTTPRequestHandler):
        mode = "good"

        def do_GET(self):
            host, path = self.headers.get("Host"), self.path
            code, body = 200, {"ok": True, "service": "mission-control", "required": False}
            if path.endswith("/api/v1/health") and Standin.mode != "old-observatory":
                body["record_kinds"] = ["alive", "end", "run"]        # the one stand-in is both services: the Observatory's health has the kinds (an older one has none), and what it gives for /control/ must equal Mission Control's
            if path.startswith("/workshop/"):
                if host not in own_names | {f"127.0.0.1:{self.server.server_address[1]}", f"localhost:{self.server.server_address[1]}"} and Standin.mode != "open":
                    code, body = 403, {"error": "bad host"}
                else:
                    body = {"sensors": []}
            elif path == "/api/v1/catalogs":
                code, body = (404, {}) if Standin.mode == "no-workshop" else (200, {"catalogs": []})
            elif path == "/api/v1/lessons":
                code, body = (404, {}) if Standin.mode == "no-workshop" else (200, {"lessons": [] if Standin.mode == "no-lessons" else [{"id": "stereo-depth"}]})
            raw = json.dumps(body).encode()
            self.send_response(code)
            self.send_header("Content-Length", str(len(raw)))
            self.end_headers()
            self.wfile.write(raw)

        def log_message(self, *_):
            pass

    stand = http.server.HTTPServer(("127.0.0.1", 0), Standin)
    threading.Thread(target=stand.serve_forever, daemon=True).start()
    sp = stand.server_address[1]
    SS = {**S, "viewer_port": sp, "control_port": sp, "workshop_port": sp}

    def smoke_out(**kw):
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            ok_ = d.smoke(SS, browser=False, **kw)
        return ok_, buf.getvalue()

    ok_s, out_s = smoke_out(hosts=[X3])
    check("the smoke checks the Workshop: its own route, /workshop/ and /workshop/api/v1/sensors through the Observatory for loopback and for each name (sent to 127.0.0.1 with that Host), "
          "and a foreign Host refused with 403",
          ok_s and "PASS the Workshop is healthy" in out_s and f"PASS /workshop/ answers through the Observatory, sent as Host 127.0.0.1:{sp}" in out_s
          and f"PASS /workshop/ answers through the Observatory, sent as Host {X3}" in out_s and f"PASS /workshop/api/v1/sensors lists the catalog through the Observatory, sent as Host {X3}" in out_s
          and "PASS a foreign Host on /workshop/ is refused with 403" in out_s, out_s)
    check("... and its summary lists the names /workshop/ answers to; with none, it says it answers on this machine only", f"/workshop/ answers to Host: 127.0.0.1:{sp}, localhost:{sp}, {X3}" in out_s
          and "no name beyond loopback" in smoke_out(hosts=[])[1])
    ok_s, out_s = smoke_out(hosts=["other.example:1"])
    check("a name the Observatory does not answer to fails the smoke, naming it", not ok_s and "FAIL /workshop/ answers through the Observatory, sent as Host other.example:1" in out_s and "SMOKE FAIL" in out_s, out_s[-500:])
    Standin.mode = "open"
    ok_s, out_s = smoke_out(hosts=[X3])
    check("an Observatory that answers a foreign Host fails the smoke", not ok_s and "FAIL a foreign Host on /workshop/ is refused with 403" in out_s, out_s[-400:])
    Standin.mode = "no-workshop"
    ok_s, out_s = smoke_out(hosts=[X3])
    check("a Workshop that does not answer fails the smoke", not ok_s and "FAIL the Workshop is healthy" in out_s, out_s[-400:])
    Standin.mode = "no-lessons"
    ok_s, out_s = smoke_out(hosts=[X3])
    check("a Workshop that answers /api/v1/lessons with no lesson (an image without lessons/) fails the smoke, naming the folder", not ok_s and "FAIL the Workshop lists at least one lesson" in out_s
          and "SMOKE FAIL" in out_s, out_s[-500:])
    Standin.mode = "good"
    ok_s, out_s = smoke_out(hosts=[X3])
    check("... and one that lists a lesson passes it, and a stack with no Workshop does not ask", ok_s and "PASS the Workshop lists at least one lesson" in out_s and "lesson" not in smoke_out()[1], out_s[-500:])
    Standin.mode = "old-observatory"
    ok_s, out_s = smoke_out(hosts=[X3])
    check("an Observatory whose health does not list `alive` fails the smoke when the Workshop is in the stack (its reader's heartbeat would count as rejects)",
          not ok_s and "FAIL the Observatory reads the `alive` record" in out_s and "SMOKE FAIL" in out_s, out_s[-500:])
    ok_s, out_s = smoke_out()
    check("... and a stack with no Workshop does not ask (a rollback to a commit before it)", ok_s and "`alive`" not in out_s, out_s)
    Standin.mode = "good"
    ok_s, out_s = smoke_out(hosts=[X3])
    check("an Observatory that lists `alive` passes that line", ok_s and "PASS the Observatory reads the `alive` record" in out_s, out_s[-500:])
    ok_s, out_s = smoke_out()
    check("hosts None (no Workshop in this stack): none of its checks run, every other one still does", ok_s and "orkshop" not in out_s and "PASS the Observatory is healthy" in out_s, out_s)
    cmds = []
    d.subprocess.run = lambda cmd, **kw: cmds.append(list(cmd)) or subprocess.CompletedProcess(cmd, 0, "", "")
    try:
        with contextlib.redirect_stdout(io.StringIO()):
            d.smoke(SS, browser=True, hosts=[])
            d.smoke(SS, browser=True)
    finally:
        d.subprocess.run = real_run
    check("the browser smoke gets --workshop (the inventory page and the app switcher's three links) when the stack has the Workshop, and not otherwise", "--workshop" in cmds[0] and "--workshop" not in cmds[1], cmds)
    # `smoke` alone uses what the last deploy recorded, with the installation's name and --host-name
    seen_hosts = []
    d.smoke = lambda s_, browser=True, **kw: seen_hosts.append(kw.get("hosts", "unset")) or True
    SM = {**S, "deploy_state": str(tmp / "smoke-rec"), "installation": str(w_file), "host_names": ["n:1"]}
    try:
        with contextlib.redirect_stdout(io.StringIO()):
            d.cmd_smoke(type("A", (), {"no_browser": True}), SM)
            d.write_state(SM, one, one[:12], t1, hosts=["rec:2"])
            d.cmd_smoke(type("A", (), {"no_browser": True}), SM)
            d.write_state(SM, one, one[:12], t1, hosts=[])
            d.cmd_smoke(type("A", (), {"no_browser": True}), {**SM, "host_names": [], "installation": "none"})
    finally:
        d.smoke = real_smoke_fn
    check("`smoke` with nothing recorded leaves the Workshop out; with a record it checks the recorded names, the installation's and --host-name; \"none\" and no installation: no names",
          seen_hosts == ["unset", [X3, "n:1", "rec:2"], []], seen_hosts)
    stand.shutdown()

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
        check("... the deploy records the hosts (the installation's `observatory` netloc) in the state, for the rollback and the smoke", d.read_state(S3).get("hosts") == ["127.0.0.1:18070"], d.read_state(S3))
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
    check("the defaults are the deployed stack's: project robotics-lab, the Observatory on 8070, Mission Control on 8060, the Workshop on 8075, loopback",
          d.DEFAULTS["project"] == "robotics-lab" and d.DEFAULTS["viewer_port"] == 8070 and d.DEFAULTS["control_port"] == 8060 and d.DEFAULTS["workshop_port"] == 8075)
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
          and all("/work/robotics-lab" not in (d.REPO / f).read_text() for f in ("apps/observatory/compose.yml", "apps/mission-control/compose.yml", "apps/workshop/compose.yml")))

obs = (d.REPO / "apps/observatory/compose.yml").read_text()
check("the Observatory's container sees every data folder its pages read, each read only: runs, scenes and evaluations (the compare page, RFC-0051)",
      all(f'target: /data/{n}\n        read_only: true' in obs for n in ("runs", "scenes", "evaluations")), obs[:200])
check("... and the deploy creates each before the containers start", all(f'"/{n}"' in Path(d.__file__).read_text() for n in ("runs", "scenes", "evaluations")))

print("test_deploy", "FAIL: " + ", ".join(failures) if failures else "PASS")
sys.exit(1 if failures else 0)
