#!/usr/bin/env python3
"""Deploy the platform (the Observatory, Mission Control and the Workshop, one origin) from a NAMED commit, then prove it with a smoke (phase 5 item 4c, units C2, C3).

    scripts/deploy.py up --commit <sha|ref> [--dry-run] [options]     build that commit, replace what runs, record it, run the smoke
    scripts/deploy.py rollback [--dry-run]                            deploy the commit that ran before the current one
    scripts/deploy.py record --commit <sha>                           say what runs now was built from that commit (nothing is touched), so the first deploy can be rolled back
    scripts/deploy.py smoke                                           health of the three, /lib/, /workshop/ through the Observatory, the pages in headless Chromium, now
    scripts/deploy.py status                                          what is recorded, what runs

Why it is a script and not `make stack-up`: that builds whatever the checkout holds, under the tag `local`, and a solo Observatory project holding
:8070 has to be taken down by hand first. Here the commit is an argument (there is no default: a deploy names what it deploys), it is exported with
`git archive` into a folder of its own (<deploy-state>/trees/<sha12>, never the working tree), the images are tagged by it (observatory:<sha12>,
mission-control:<sha12>, workshop:<sha12>), the solo project is taken down after the build and not before it, and the deployed sha is written to
<deploy-state>/<project>.json, which `rollback` reads. Before the new containers start, `up` copies the sqlite state they migrate (Mission Control's store, the Observatory's index) to <deploy-state>/state-copies/<project>/<sha12>, and `rollback` restores the copy of the commit it returns to, saying what that drops. The profile store (<installation state>/profiles) is copied into the same folder (`profiles/`) and never restored.

What the stack is, beyond the three compose files (the Observatory's and Mission Control's stay as they are, bridge networking, for `make stack-up`; the Workshop's is on the host's network in its own file too, because it serves loopback only): the three containers share the host's
network and listen on loopback only. The navigator API is TCP on the host's 127.0.0.1 (the installation names `127.0.0.1:8061`), and a bridged
container cannot reach a host loopback port; with the host's network the installation file's addresses mean the same in the container as outside. The
Observatory is told where Mission Control is (OBSERVATORY_CONTROL) and proxies it at /control/ (RFC-0024 step 3), and where the Workshop is (OBSERVATORY_WORKSHOP) and forwards /workshop/ to it (RFC-0042, ADR-0038 as amended 2026-12-21: "We should by default start all 3 apps"). The Observatory answers /workshop/ only to a Host it knows: 127.0.0.1 and localhost on its port, and OBSERVATORY_HOSTS, which is the host:port of the installation's `observatory` URL and each `--host-name NAME:PORT` (the address a browser elsewhere reaches it at); the list is recorded in the deploy state, so `rollback` and `smoke` reuse it, and a deploy with no name beyond loopback warns that /workshop/ then answers on this machine only. Mission Control's container gets,
from the installation file, at the same paths and under the same UID: the file itself (read only), each robot's gate socket (a robot with a `pollen` environment: the host service's whole sockets folder `<state>/host/<robot>-pollen/sim/`, read only and made at the deploy, up or not, so a robot brought up later is reached; one on MuJoCo: nothing, its gate is host:port), its registration's folder
(description and meshes, read only) and the profile store (read write). It gets no data folder, no index: it reads runs only through the Observatory's
API (RFC-0024 question 5). The Workshop's container gets, from the installation, at the same paths and under the same UID: the file itself (read only), the Workshop's state folder (`layout.workshop`, read write, made at the deploy), the folder of a `units` file that is outside it (read write), the private `catalog` (read write) and each of `catalogs` (read only) and, when the installation has a `gateway`, its `key_file` (the file alone, read only, never its folder; refused, a dry run included, when it is missing, not mode 0600 or stricter, or not the deploying user's); no recordings folder and no data folder (it reads runs through the Observatory's API). The private catalog is the installation's `catalog`, else the Workshop's own default folder (`outpost_workshop.catalogs.default_private_folder`, worked out on the host and given to the container as `--catalog`, so the container never computes a documents folder); a default that is not a folder on this machine is refused, a dry run included: start the Workshop once here, or name `catalog`. The Workshop has no health route of its own: /api/v1/catalogs (it reads the catalogs' files and asks no reader) is its health check. All of it is the generated overlay (`overlay()`), printed by --dry-run. It is computed from the installation when `up` runs, so an installation change (a robot added, a gate moved) needs `up` again: a container restart reads the new file against the old mounts. A robot already in the installation needs no `up` to be brought up or down.

`--context NAME` (the X3's staging engine: `--context staging`) puts `--context NAME` on every docker call; a DOCKER_CONTEXT in the environment that differs from it is refused. `--robots-dir` may be a folder outside
the checkout (the generated meshes are not in git).

Standard library only. Needs Docker Compose 2.24 or newer (`!reset`) and git; the browser smoke alone also needs `uv` and the Observatory's environment (`make sync-observatory`): `--no-browser` needs neither."""

import argparse
import datetime
import fcntl
import json
import os
import re
import shutil
import sqlite3
import stat
import subprocess
import sys
import tarfile
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "libs" / "runfile" / "src"))
sys.path.insert(0, str(REPO / "apps" / "workshop" / "src"))      # outpost_workshop.catalogs imports the standard library only: the Workshop's own rule for its default catalog
from outpost_workshop.catalogs import default_private_folder  # noqa: E402
from runfile import installation as inst_mod  # noqa: E402
from runfile import layout  # noqa: E402

# the deployed stack's settings: the projects' names and ports, and the installation file
DEFAULTS = {
    "project": "robotics-lab", "solo_project": "observatory", "viewer_port": 8070, "control_port": 8060, "workshop_port": 8075,
    "installation": "~/.config/outpost/installation.json",
}
# the settings that are folders: not given, each is the installation's layout (runfile.layout, ADR-0043), asked when first used
FOLDERS = {"data": layout.data, "index_dir": layout.index_dir, "control_state": layout.control, "deploy_state": layout.deploy}


class Settings(dict):
    """The settings; a folder that was not given is worked out from the installation file on first use, so a command that needs none (smoke, status
    of a machine with no state) names none."""

    def __missing__(self, key):
        if key not in FOLDERS:
            raise KeyError(key)
        inst = None
        if self["installation"] != "none":
            try:
                inst = inst_mod.load(Path(self["installation"]), required=False)
            except inst_mod.InstallationError as exc:
                raise DeployError(f"{key}: {exc}") from None
        try:
            self[key] = str(FOLDERS[key](inst))
        except inst_mod.NotNamed as exc:
            raise DeployError(f"{key} is not given (--{key.replace('_', '-')}) and the installation does not name it: {exc}") from None
        return self[key]

ARCHIVE = ["compose.yml", "apps/observatory", "apps/mission-control", "apps/workshop", "libs", "sensors", "lessons"]       # what the three Dockerfiles and compose files read (the Workshop's image holds sensors/ and lessons/)
WAIT_S = 900        # the Observatory indexes every run on its first start (its image allows 600 s before it must answer)


class DeployError(Exception):
    pass


def docker_cli(context: str | None) -> list:
    """The docker command every call starts from: with a context, `--context NAME` on the command line (not the environment alone, which a caller can
    lose), so the X3's staging engine is never confused with the shared one."""
    return ["docker", "--context", context] if context else ["docker"]


def say(text: str = "") -> None:
    print(text, flush=True)


def run(cmd: list, env: dict | None = None, check: bool = True, capture: bool = False, cwd: Path | None = None) -> subprocess.CompletedProcess:
    say("  $ " + " ".join(str(c) for c in cmd))
    p = subprocess.run([str(c) for c in cmd], env={**os.environ, **(env or {})}, cwd=cwd, text=True, capture_output=capture)
    if check and p.returncode:
        raise DeployError(f"{cmd[0]} {cmd[1] if len(cmd) > 1 else ''} failed (exit {p.returncode})" + (f": {p.stderr.strip()[-400:]}" if capture else ""))
    return p


# --- the commit and its tree ------------------------------------------------------------------------------------------

def resolve_commit(ref: str, repo: Path = REPO) -> str:
    p = subprocess.run(["git", "-C", str(repo), "rev-parse", "--verify", "--quiet", f"{ref}^{{commit}}"], text=True, capture_output=True)
    if p.returncode:
        raise DeployError(f"{ref!r} is not a commit of {repo}")
    return p.stdout.strip()


def tree_of(settings: dict, sha: str) -> Path:
    return Path(settings["deploy_state"]) / "trees" / sha[:12]


def export_tree(settings: dict, sha: str, repo: Path = REPO) -> Path:
    """The commit's files that the build reads, in a folder of their own; one that is there already (marked with its sha) is reused, so a rollback
    builds what the first deploy built."""
    dest = tree_of(settings, sha)
    mark = dest / ".deployed-from"
    if mark.is_file() and mark.read_text().strip() == sha:
        return dest
    if dest.exists():
        raise DeployError(f"{dest} exists and is not the export of {sha}: move it away")
    dest.parent.mkdir(parents=True, exist_ok=True)
    part = dest.with_name(dest.name + f".part{os.getpid()}")
    part.mkdir()
    with subprocess.Popen(["git", "-C", str(repo), "archive", "--format=tar", sha, "--", *ARCHIVE], stdout=subprocess.PIPE) as p:
        with tarfile.open(fileobj=p.stdout, mode="r|") as tar:
            tar.extractall(part, filter="data")
        if p.wait():
            raise DeployError(f"git archive {sha} failed")
    (part / ".deployed-from").write_text(sha + "\n")
    part.rename(dest)
    return dest


# --- the overlay: what the installation file asks the container for ----------------------------------------------------

def _bind(path: Path, read_only: bool) -> str:
    """One bind mount at the same path inside; a source that is missing is an error, not a folder Docker makes (a socket's path made a directory
    would hide the gate that comes later)."""
    return (f"      - {{type: bind, source: {json.dumps(str(path))}, target: {json.dumps(str(path))}, read_only: {str(read_only).lower()}, "
            f"bind: {{create_host_path: false}}}}")


def _sockets_in(folder: Path, but: Path) -> list:
    try:
        return sorted(e.name for e in folder.iterdir() if e != but and stat.S_ISSOCK(e.lstat().st_mode))
    except OSError:
        return []


HOST_READ_S = 3.0
# Where an environment's host service keeps its gate's Unix socket, under <installation state>/host/<robot>-<environment>/ (libs/simhost service.py `_state_dir`): Pollen's
# driver puts duck-sim's own folder there (`sim`, drivers.py `Pollen._host`) and never removes it (a restart unlinks and binds files in it); the slot folder above it holds the
# truth token (up.json) and is not for the container. A LEGO robot's gate on MuJoCo is host:port on the host's network: nothing to mount.
SOCKET_FOLDERS = {"pollen": "sim"}
TCP_GATES = {"mujoco"}


def _environment_gate(entry) -> tuple:
    """(the gate's socket, why not): where the entry's host service says its robot's gate listens now. A gate that is `host:port` is reached over the host's own network and needs no
    mount (None, None); the host service not answering, or the robot not up in it, says why in the second place."""
    try:
        with urllib.request.urlopen(entry.host.rstrip("/") + "/environments", timeout=HOST_READ_S) as r:
            rows = json.loads(r.read()).get("environments") or []
    except (OSError, ValueError) as exc:
        return None, f"the host service at {entry.host} did not answer ({exc})"
    row = next((x for x in rows if (x.get("robot"), x.get("environment")) == (entry.robot, entry.environment)), None)
    if row is None:
        return None, f"the host service at {entry.host} has no entry for {entry.robot} in {entry.environment}"
    if not row.get("up") or not row.get("gate"):
        return None, f"{entry.robot} is not up in {entry.environment} at {entry.host}"
    gate = str(row["gate"])
    return (Path(gate), None) if gate.startswith("/") else (None, None)


def installation_mounts(inst, create: bool) -> tuple:
    """(the mounts, the notes) Mission Control's container needs for the robots this installation runs. A gate's socket is mounted by its folder when
    nothing else that is a socket lives there (the gate may then restart; its new socket is seen), by the socket itself when the folder holds
    other sockets (the robot's own: the container must reach the robot only through the gate, RFC-0017), else not at all. The profile store is
    the one writable mount; `create` makes it on the host when it is not there, and the folder a host service keeps its gate's socket in (SOCKET_FOLDERS)."""
    mounts, notes = [], []
    seen: set = set()

    def add(path: Path, ro: bool):
        if path not in seen:
            seen.add(path)
            mounts.append(_bind(path, ro))

    add(inst.source, True)
    store = inst.state / "profiles" if inst.state else None
    for name, r in sorted(inst.robots.items()):
        if r.gate:
            folder = r.gate.parent
            others = _sockets_in(folder, r.gate)
            if others and r.gate.exists():
                add(r.gate, False)
                notes.append(f"{name}: the gate's folder {folder} holds other sockets ({', '.join(others)}): only the gate's socket {r.gate.name} is mounted, "
                             f"so after the gate restarts, `docker restart` Mission Control (or give the gate a folder of its own)")
            elif others:
                notes.append(f"{name}: the gate's socket {r.gate} is not there and its folder holds other sockets ({', '.join(others)}): NOT mounted "
                             f"(the container would reach the robot past the gate); start the gate, then deploy again")
            elif folder.is_dir():
                add(folder, False)
            else:
                notes.append(f"{name}: the gate's folder {folder} is not there: not mounted; start the gate, then deploy again")
        if r.registration:
            if r.registration.parent.is_dir():
                add(r.registration.parent, True)
            else:
                notes.append(f"{name}: the registration's folder {r.registration.parent} is not there: not mounted")
        if r.profile and r.profile.parent != store:
            add(r.profile.parent, False)
    for e in inst.environments:     # a robot with environments: its gate is the host service's, in the service's own folder (ADR-0040 decision 11)
        if e.environment in TCP_GATES:
            continue
        sub = SOCKET_FOLDERS.get(e.environment)
        if sub is not None and inst.state:
            folder = Path(inst.state) / "host" / f"{e.robot}-{e.environment}" / sub
            if create:
                folder.mkdir(parents=True, exist_ok=True)       # a bind mount's source must be there (create_host_path false), and the robot may come up after this deploy
            add(folder, True)
            gate, _ = _environment_gate(e)
            if gate is not None and gate.parent != folder:
                notes.append(f"{e.robot} in {e.environment}: the host service's gate socket {gate} is not in {folder}: NOT reachable; the deploy's idea of the service's folder is out of date")
            notes.append(f"{e.robot} in {e.environment}: {folder} is mounted read only, whether the robot is up or not (a gate brought up after the deploy is reached); it holds the robot's own "
                         f"sockets beside the gate's, which Mission Control can reach but must not use (RFC-0017); the slot folder above it, with the truth token, is not mounted")
            continue
        gate, why = _environment_gate(e)
        if why:
            notes.append(f"{e.robot} in {e.environment}: its gate's socket is not mounted ({why}); bring it up, then deploy again")
        elif gate is not None and not gate.exists():
            notes.append(f"{e.robot} in {e.environment}: the gate's socket {gate} is not there: not mounted; bring it up, then deploy again")
        elif gate is not None:
            add(gate, False)
            notes.append(f"{e.robot} in {e.environment}: only the gate's socket {gate} is mounted (the folder is the host service's, with the robot's own sockets), "
                         f"so after the gate restarts, `docker restart` Mission Control")
    if store:
        if create and not store.is_dir():
            store.mkdir(parents=True, exist_ok=True)
        if store.is_dir():
            add(store, False)
        else:
            notes.append(f"the profile store {store} is not there yet (it is made at the deploy); until then the robot's own profile is read")
    return mounts, notes


HOST_NAME = re.compile(r"[A-Za-z0-9]([A-Za-z0-9.-]*[A-Za-z0-9])?:[0-9]{1,5}")


def host_name(text: str) -> str:
    """`--host-name NAME:PORT`: a Host header as a browser sends it (a host name or an IPv4 address, a colon, the port the Observatory is reached at)."""
    if not HOST_NAME.fullmatch(text) or not 0 < int(text.rpartition(":")[2]) < 65536:
        raise argparse.ArgumentTypeError(f"{text!r} is not NAME:PORT (a host name or address, a colon, a port from 1 to 65535: x3.tailnet.ts.net:8070)")
    return text.lower()


def loopback_names(port: int) -> list:
    return [f"127.0.0.1:{port}", f"localhost:{port}"]


def hosts_of(s: dict, inst, recorded=()) -> list:
    """The host:port names, beyond the Observatory's two loopback ones, its /workshop/ answers to (OBSERVATORY_HOSTS): the installation's `observatory` URL's, each --host-name,
    and, for a rollback or a smoke, what the deploy state recorded."""
    names = []
    if inst is not None and inst.observatory:
        names.append(urllib.parse.urlsplit(inst.observatory).netloc.rpartition("@")[2].lower())
    names += s.get("host_names") or []
    names += list(recorded)
    own = loopback_names(s["viewer_port"])
    return [n for i, n in enumerate(names) if n and n not in own and n not in names[:i]]


def private_catalog(inst) -> tuple:
    """(the private catalog's folder, why): the installation's `catalog`, else the Workshop's own default (`outpost_workshop.catalogs.default_private_folder`), worked out
    HERE, on the host, and given to the container as --catalog: a container has no documents folder of the person's, and must never compute one. A default that is not a
    folder on this machine is refused: the Workshop makes it when it starts, and a bind mount's source must be there."""
    if inst is not None and inst.catalog is not None:
        return inst.catalog, "the installation's `catalog`"
    folder = default_private_folder()
    if not folder.is_dir():
        raise DeployError(f"the installation names no `catalog` and the Workshop's default private catalog {folder} is not a folder on this machine: start the Workshop once on this "
                          f"machine (`outpost-workshop serve`, which makes it), or name `catalog` in the installation")
    return folder, "the Workshop's default (the installation names no `catalog`)"


def check_key_file(path: Path) -> None:
    """Refuse a gateway key file the Workshop would refuse (outpost_modelgate.keyfile's checks: a regular file, no symlink, no group or world access, the deploying user's), here
    at deploy time, a dry run too, rather than as a container that cannot start a model call. The key is never read: only the file's metadata."""
    try:
        fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW)
    except OSError as exc:
        raise DeployError(f"the installation's gateway.key_file {path} cannot be opened ({exc.strerror}): make it (mode 0600, yours), or take `gateway` out of the installation") from None
    try:
        st = os.fstat(fd)
    finally:
        os.close(fd)
    if not stat.S_ISREG(st.st_mode):
        raise DeployError(f"the installation's gateway.key_file {path} is not a regular file")
    if st.st_mode & 0o077:
        raise DeployError(f"the installation's gateway.key_file {path} is group- or world-accessible (mode {st.st_mode & 0o777:04o}): chmod 600 it")
    if st.st_uid != os.geteuid():
        raise DeployError(f"the installation's gateway.key_file {path} is not owned by the deploying user (uid {os.geteuid()})")


def workshop_mounts(inst, create: bool) -> tuple:
    """(the mounts, the notes, the Workshop's state folder, the private catalog, why that one) for the Workshop's container, from the installation, at the same paths: the file
    (read only), the state folder (layout.workshop, read write, made when `create`), the folder of a `units` file outside it (read write), the private catalog (read write: a
    person promotes a page in it; the installation's, else the Workshop's default, `private_catalog`), each of `catalogs` (read only), and the `gateway`'s key file when there is
    one (the file, not its folder, which may hold other keys; read only; checked by `check_key_file`, a dry run too). No data folder and no recordings folder: the Workshop reads runs through the
    Observatory's API. A folder that is not there is not mounted and is said: the Workshop reports it as a catalog problem."""
    try:
        state = layout.workshop(inst)
    except inst_mod.NotNamed as exc:
        raise DeployError(f"the Workshop's state folder: {exc}") from None
    catalog, why = private_catalog(inst)
    mounts, notes, seen = [], [], set()

    def add(path: Path, ro: bool):
        if path not in seen:
            seen.add(path)
            mounts.append(_bind(path, ro))

    def add_dir(path: Path, ro: bool, what: str):
        if path.is_dir():
            add(path, ro)
        else:
            notes.append(f"the Workshop's {what} {path} is not there: not mounted (the Workshop reports it); make it, then deploy again")

    add(inst.source, True)
    if create:
        state.mkdir(parents=True, exist_ok=True)
    add(state, False)
    if inst.units is not None and state not in inst.units.parents:
        add_dir(inst.units.parent, False, "units file's folder")
    add_dir(catalog, False, "private catalog")
    for i, folder in enumerate(inst.catalogs):
        add_dir(folder, True, f"catalogs[{i}]")
    if inst.gateway is not None:
        check_key_file(inst.gateway.key_file)
        add(inst.gateway.key_file, True)
    return mounts, notes, state, catalog, why


def resolver_mount(conf: Path = Path("/etc/resolv.conf")) -> str | None:
    """The host's resolver file, mounted as the container's, when every nameserver in it is loopback (systemd-resolved's stub). Docker drops a
    loopback nameserver from a container's copy even on the host's network, and the tailnet's MagicDNS names (the telemetry hosts) then do not
    resolve; on the host's network the stub itself is reachable. None for an ordinary resolver, or no file."""
    try:
        real = conf.resolve(strict=True)
        servers = [ln.split()[1] for ln in real.read_text().splitlines() if ln.startswith("nameserver") and len(ln.split()) > 1]
    except OSError:
        return None
    if not servers or not all(s.startswith("127.") or s == "::1" for s in servers):
        return None
    return (f"      - {{type: bind, source: {json.dumps(str(real))}, target: /etc/resolv.conf, read_only: true, "
            f"bind: {{create_host_path: false}}}}")


def overlay(s: dict, inst, tree: Path, mounts: list, scope: str | None, wmounts: list | None = None, hosts: list = (), catalog: Path | None = None) -> str:
    """The compose file laid over the repository's three (YAML; JSON strings are YAML strings). `wmounts` None: no Workshop (a rollback to a commit that has none)."""
    vport, cport, wport = s["viewer_port"], s["control_port"], s["workshop_port"]

    def check(port: int, route: str = "/api/v1/health") -> str:
        return json.dumps(["CMD", "python", "-c", f"import urllib.request; urllib.request.urlopen('http://127.0.0.1:{port}{route}', timeout=2)"])

    home = os.environ.get("HOME", "/")
    env = [f"      MISSION_CONTROL_BIND: \"127.0.0.1:{cport}\"", f"      HOME: {json.dumps(home)}"]
    if inst is not None:
        env.append(f"      OUTPOST_INSTALLATION: {json.dumps(str(inst.source))}")
    if scope:
        env.append(f"      MISSION_CONTROL_REQUIRE_TOKENS: {scope}")
    return "\n".join([
        "# generated by scripts/deploy.py: do not edit (see its docstring)",
        "services:",
        "  observatory:",
        "    network_mode: host",
        "    ports: !reset []",
        f"    command: [\"observatory\", \"--data\", \"/data\", \"serve\", \"--bind\", \"127.0.0.1:{vport}\"]",
        "    environment:",
        f"      OBSERVATORY_CONTROL: \"http://127.0.0.1:{cport}\"",
        *([f"      OBSERVATORY_WORKSHOP: \"http://127.0.0.1:{wport}\"", f"      OBSERVATORY_HOSTS: {json.dumps(','.join(hosts))}"] if wmounts is not None else []),
        "    healthcheck:",
        f"      test: {check(vport)}",
        "    volumes:",
        f"      - {{type: bind, source: {json.dumps(s['robots_dir'])}, target: /robots, read_only: true}}",
        "  mission-control:",
        "    network_mode: host",
        "    ports: !reset []",
        "    environment:", *env,
        "    healthcheck:",
        f"      test: {check(cport)}",
        "    volumes:", *mounts,
        *([
            "  workshop:",
            "    network_mode: host",
            "    ports: !reset []",
            "    command: " + json.dumps(["outpost-workshop", "serve", "--port", str(wport), *(["--catalog", str(catalog)] if catalog is not None else [])]),
            "    environment:",
            f"      HOME: {json.dumps(home)}",
            *([f"      OUTPOST_INSTALLATION: {json.dumps(str(inst.source))}"] if inst is not None else []),
            "    healthcheck:",
            f"      test: {check(wport, '/api/v1/catalogs')}",       # the Workshop has no /api/v1/health: this route reads the catalogs' files and asks no reader
            "    volumes:", *wmounts,
        ] if wmounts is not None else []),
        "",
    ])


def pick_scope(requested: str, control_state: Path) -> tuple:
    """(the value for MISSION_CONTROL_REQUIRE_TOKENS or None, a note). `auto`: tokens for actions (RFC-0024 question 4) when the store holds a token, else none and
    a warning: Mission Control refuses to start when tokens are required and none exists."""
    if requested in ("actions", "all"):
        return requested, f"tokens for {requested}, as asked"
    if requested == "off":
        return None, "no tokens, as asked: every client may act (the tailnet is the authentication)"
    db = control_state / "mission-control.sqlite"
    try:
        con = sqlite3.connect(f"file:{db}?mode=ro", uri=True)
        n = con.execute("SELECT COUNT(*) FROM tokens WHERE revoked_at IS NULL").fetchone()[0]
        con.close()
    except sqlite3.Error:
        n = 0
    if n:
        return "actions", f"tokens for actions only: {n} active token(s) in {db}"
    return None, (f"WARNING: no token exists in {db}, so actions need none. Make one, then deploy again: "
                  f"docker compose -p <project> exec mission-control mission-control token create --client page")


# --- settings, state ----------------------------------------------------------------------------------------------------

def settings_of(a) -> dict:
    s = Settings({k: getattr(a, k) if getattr(a, k, None) is not None else v for k, v in DEFAULTS.items()})
    s.update({k: getattr(a, k) for k in FOLDERS if getattr(a, k, None) is not None})
    s["robots_dir"] = str(Path(a.robots_dir).resolve()) if a.robots_dir else str(REPO / "robots")
    s["control_robots"], s["context"], s["host_names"] = a.control_robots, a.context, list(getattr(a, "host_name", None) or [])
    s["tokens"], s["installation"] = a.tokens, str(Path(s["installation"]).expanduser())
    return s


def state_file(s: dict) -> Path:
    return Path(s["deploy_state"]) / f"{s['project']}.json"


def read_state(s: dict) -> dict:
    try:
        return json.loads(state_file(s).read_text())
    except FileNotFoundError:
        return {}
    except json.JSONDecodeError as e:
        raise DeployError(f"{state_file(s)} is not JSON ({e})") from None


KEEP = object()


def write_state(s: dict, sha: str, tag: str, tree: Path, now=None, hosts=KEEP) -> dict:
    """Record `sha` as current. `hosts`: the names the Observatory's /workshop/ answers to, beyond loopback, as deployed (recorded as "none" when empty, so a rollback and a
    smoke reuse them); None: this deploy has no Workshop; not given: the record's is kept (`record` touches no container)."""
    st = read_state(s)
    at = (now or datetime.datetime.now(datetime.timezone.utc)).isoformat(timespec="seconds")
    cur = st.get("current")
    if not cur or cur["sha"] != sha:        # a redeploy of the same commit keeps the one before it as `previous`
        st["previous"] = cur
    st["current"] = {"sha": sha, "tag": tag, "tree": str(tree), "at": at}
    if hosts is None:
        st.pop("hosts", None)
    elif hosts is not KEEP:
        st["hosts"] = list(hosts) or "none"
    st["project"] = s["project"]
    st.setdefault("history", []).append({"sha": sha, "at": at})
    state_file(s).parent.mkdir(parents=True, exist_ok=True)
    tmp = state_file(s).with_suffix(".tmp")
    tmp.write_text(json.dumps(st, indent=2) + "\n")
    tmp.rename(state_file(s))
    return st


# --- the smoke ----------------------------------------------------------------------------------------------------------

def _get(url: str, timeout: float = 10.0, headers: dict | None = None):
    try:
        with urllib.request.urlopen(urllib.request.Request(url, headers=headers or {}), timeout=timeout) as r:
            return r.status, r.read()
    except urllib.error.HTTPError as e:
        return e.code, e.read()
    except (urllib.error.URLError, OSError) as e:
        return 0, str(e).encode()


def smoke(s: dict, browser: bool = True, extra: list | None = None, one_origin: bool = True, expect_scope: str | None = None, hosts: list | None = None) -> bool:
    """Health of both (and of Mission Control through the Observatory's origin), /lib/ served from both, the pages in headless Chromium with no console
    error and no failed request. `hosts` (the names the Observatory's /workshop/ answers to beyond loopback; None: the stack has no Workshop, a rollback to a commit
    before it) adds the Workshop (and needs `alive` in the Observatory's health `record_kinds`: the Workshop's reader writes runs only on an Observatory that reads the heartbeat): its own route, /workshop/ and /workshop/api/v1/sensors through the Observatory once per name (sent to 127.0.0.1 with that Host), a foreign
    Host refused with 403, and its inventory page in Chromium with the app switcher's three links. Every line says PASS or FAIL; the last says SMOKE PASS or SMOKE FAIL. `one_origin` False (a rollback to a commit that has
    no proxy) leaves out what needs /control/; `expect_scope` (what the deploy asked of Mission Control) must be what the server reports: an older one
    that does not know `actions` would start with no tokens at all, and that must not pass."""
    viewer, control = f"http://127.0.0.1:{s['viewer_port']}", f"http://127.0.0.1:{s['control_port']}"
    failed = []

    def check(name: str, ok: bool, detail=""):
        say(("PASS " if ok else "FAIL ") + name + (f"  [{str(detail)[:160]}]" if detail else ""))
        if not ok:
            failed.append(name)

    def js(url):
        st, body = _get(url)
        try:
            return st, json.loads(body)
        except ValueError:
            return st, body[:80]

    st, h = js(viewer + "/api/v1/health")
    h_obs = h
    check("the Observatory is healthy", st == 200 and isinstance(h, dict) and h.get("ok") is True, h)
    st, h = js(control + "/api/v1/health")
    check("Mission Control is healthy", st == 200 and isinstance(h, dict) and h.get("ok") is True and h.get("service") == "mission-control", h)
    if one_origin:
        st, h2 = js(viewer + "/control/api/v1/health")
        check("... and so is it through the Observatory's address (one origin)", st == 200 and h2 == h, (st, h2))
    st, t = js((viewer + "/control" if one_origin else control) + "/api/v1/tokens")
    seen = (t.get("scope") or "all") if st == 200 and isinstance(t, dict) and t.get("required") else None      # a server before the scopes says only `required`
    check("tokens: " + (f"required for {seen}" if seen else "not required (every client may act)") + (f", as asked ({expect_scope})" if expect_scope and seen == expect_scope else ""),
          st == 200 and isinstance(t, dict) and "required" in t and (expect_scope is None or seen == expect_scope),
          t if st != 200 else ("" if seen == expect_scope or expect_scope is None else f"asked {expect_scope}, the server says {seen}"))
    for base, who in ((viewer, "the Observatory"), (control, "Mission Control")):
        for path, what in (("tokens.css", "the tokens"), ("fonts/fonts.css", "the fonts"), ("vendor/three.module.js", "three.js"), ("body/body.js", "the robot body")):
            st, _ = _get(f"{base}/lib/{path}")
            check(f"/lib/{path} ({what}) is served by {who}", st == 200, st)
    if hosts is not None:
        # RFC-0042's amendment of 2026-12-22, step 9: the Workshop's reader writes `alive` records, which an Observatory older than the heartbeat counts as rejects
        kinds = h_obs.get("record_kinds") if isinstance(h_obs, dict) else None
        check("the Observatory reads the `alive` record (its health lists it in record_kinds; the Workshop's reader writes runs only then)", isinstance(kinds, list) and "alive" in kinds,
              f"record_kinds: {kinds}")
        st, c = js(f"http://127.0.0.1:{s['workshop_port']}/api/v1/catalogs")
        check("the Workshop is healthy (it has no health route: /api/v1/catalogs answers)", st == 200 and isinstance(c, dict) and "catalogs" in c, c)
        # RFC-0049 L-2: a missing --lessons folder stops the Workshop, but a lessons/ with no lesson in it, or whose lessons are all refused, starts and lists none
        st, ls = js(f"http://127.0.0.1:{s['workshop_port']}/api/v1/lessons")
        n_lessons = len(ls["lessons"]) if st == 200 and isinstance(ls, dict) and isinstance(ls.get("lessons"), list) else 0
        check("the Workshop lists at least one lesson (the image carries lessons/)", n_lessons >= 1, ls if st != 200 or n_lessons == 0 else "")
        for name in [loopback_names(s["viewer_port"])[0], *hosts]:
            hdr = {"Host": name}
            st, _ = _get(viewer + "/workshop/", headers=hdr)
            check(f"/workshop/ answers through the Observatory, sent as Host {name}", st == 200, st)
            st, body = _get(viewer + "/workshop/api/v1/sensors", headers=hdr)
            try:
                listed = json.loads(body)
            except ValueError:
                listed = None
            check(f"/workshop/api/v1/sensors lists the catalog through the Observatory, sent as Host {name}", st == 200 and isinstance(listed, dict) and "sensors" in listed, (st, body[:80]))
        st, _ = _get(viewer + "/workshop/", headers={"Host": "foreign.invalid"})
        check("a foreign Host on /workshop/ is refused with 403", st == 403, st)
        say(f"  /workshop/ answers to Host: {', '.join([*loopback_names(s['viewer_port']), *hosts])}" + ("" if hosts else "   (no name beyond loopback: it answers on this machine only)"))
    if browser:
        cmd = ["uv", "run", "--project", str(REPO / "apps" / "observatory"), "--frozen", "python", str(REPO / "scripts" / "smoke_pages.py"),
               "--viewer", viewer, "--control", control, *(extra or []), *([] if one_origin else ["--no-one-origin"]), *(["--workshop"] if hosts is not None else [])]
        say("  $ " + " ".join(cmd))
        p = subprocess.run(cmd, env={**os.environ, "TMPDIR": os.environ.get("TMPDIR", str(Path.home() / ".cache" / "robotics-lab-tests"))})
        check("the pages load in headless Chromium with no console error and no failed request", p.returncode == 0, f"exit {p.returncode}")
    say("SMOKE FAIL: " + "; ".join(failed) if failed else "SMOKE PASS")
    return not failed


# --- the state the containers migrate: copied before the new ones start, put back by a rollback ------------------------

# (the settings key of the folder, the sqlite file in it): Mission Control's store migrates its schema at start (store.py), the Observatory's index
# adds a column (runfile.index). A newer one refuses to open under the older code, so a rollback needs the file as the older commit left it.
STATE_FILES = (("control_state", "mission-control.sqlite"), ("index_dir", "index.sqlite"))


def backup_dir(s: dict, sha: str) -> Path:
    return Path(s["deploy_state"]) / "state-copies" / s["project"] / sha[:12]


def read_copy(s: dict, sha: str) -> dict | None:
    try:
        return json.loads((backup_dir(s, sha) / "manifest.json").read_text())
    except (FileNotFoundError, json.JSONDecodeError):
        return None


def snapshot_state(s: dict, sha: str, now=None, profiles: Path | None = None) -> dict:
    """Copy the sqlite state the running containers hold to <deploy-state>/state-copies/<project>/<sha12>/, `sha` being the commit that wrote it. The copy is made
    with sqlite's backup API, so it is consistent while the old container still has the file open (what is in its -wal file is in the copy). A folder with no
    sqlite yet has nothing to copy. The profile store (`profiles`, <installation state>/profiles) is copied into it as `profiles/`, when it is there: a copy for the operator, never
    put back (`restore_state` does not read it). A copy of the same commit made before is replaced."""
    dest = backup_dir(s, sha)
    part = dest.with_name(dest.name + f".part{os.getpid()}")
    shutil.rmtree(part, ignore_errors=True)
    part.mkdir(parents=True)
    files = []
    for key, name in STATE_FILES:
        src = Path(s[key]) / name
        if not src.is_file():
            continue
        con, out = sqlite3.connect(f"file:{src}?mode=ro", uri=True), sqlite3.connect(part / name)
        try:
            con.backup(out)
        except sqlite3.Error as exc:
            raise DeployError(f"cannot copy {src} before the new containers start: {exc}") from None
        finally:
            out.close()
            con.close()
        files.append(name)
    if profiles is not None and profiles.is_dir():
        shutil.copytree(profiles, part / "profiles", symlinks=True)
        files.append("profiles")
    at = (now or datetime.datetime.now(datetime.timezone.utc)).isoformat(timespec="seconds")
    manifest = {"sha": sha, "at": at, "files": files}
    (part / "manifest.json").write_text(json.dumps(manifest) + "\n")
    shutil.rmtree(dest, ignore_errors=True)
    part.rename(dest)
    return manifest


def restore_state(s: dict, sha: str) -> dict | None:
    """Put back the copy that belongs to `sha` (the containers must be stopped): each file replaces the live one, and the live one's -wal and -shm go with it.
    None when there is no copy."""
    manifest = read_copy(s, sha)
    if manifest is None:
        return None
    for key, name in STATE_FILES:
        if name not in manifest["files"]:
            continue
        live = Path(s[key]) / name
        live.parent.mkdir(parents=True, exist_ok=True)
        tmp = live.with_name(name + ".restoring")
        shutil.copyfile(backup_dir(s, sha) / name, tmp)
        for extra in ("-wal", "-shm"):
            Path(str(live) + extra).unlink(missing_ok=True)
        tmp.rename(live)
    return manifest


def keep_and_restore(s: dict, sha: str, verb: str, c, profiles: Path | None = None) -> None:
    """Before the new containers start: copy the state of the commit that runs now; for a rollback, then stop the stack and put back the copy of the commit
    it returns to, saying what that drops."""
    cur = read_state(s).get("current")
    key = cur["sha"] if cur else "unrecorded"
    made = snapshot_state(s, key, profiles=profiles)
    say(f"copied the state the running containers hold ({', '.join('the profile store (never restored)' if f == 'profiles' else f for f in made['files']) or 'none yet'}), as commit {key[:12]} wrote it: {backup_dir(s, key)}")
    if verb != "rollback":
        return
    want = read_copy(s, sha)
    if want is None:
        say(f"WARNING: no copy of the state of commit {sha[:12]} exists ({backup_dir(s, sha)}): the state stays as the commit that ran last left it, and an older "
            f"Mission Control may refuse a store it did not write (schema version newer than it knows)")
        return
    c.do("stop")
    restore_state(s, sha)
    say(f"restored the state of commit {sha[:12]} ({', '.join(f for f in want['files'] if f != 'profiles')}), the copy made at {want['at']}."
        + (" The profile store is not restored: its copy is kept for the operator." if "profiles" in want["files"] else ""))
    say(f"  dropped: everything written since then (Mission Control's goals, runs, tokens, sites and settings in the store, the Observatory's index entries; the run "
        f"files themselves are the Observatory's data and stay). The state that was replaced is kept in {backup_dir(s, key)}")


# --- the deploy ---------------------------------------------------------------------------------------------------------

class Compose:
    def __init__(self, s: dict, tree: Path | None, overlay_file: Path | None, tag: str, scope: str | None, workshop_env: dict | None = None):
        self.s, self.tree, self.overlay_file = s, tree, overlay_file
        robots = s["control_robots"] or (str(tree / "apps" / "mission-control" / "robots.example") if tree else "<tree>/apps/mission-control/robots.example")
        self.env = {
            "OBSERVATORY_DATA": s["data"], "OBSERVATORY_INDEX_DIR": s["index_dir"], "OBSERVATORY_IMAGE_TAG": tag,
            "OBSERVATORY_STATE": s["index_dir"],      # the name an older commit's compose file reads for the same folder (a rollback builds that commit's own files)
            "OBSERVATORY_UID": str(os.getuid()), "OBSERVATORY_GID": str(os.getgid()),
            "OBSERVATORY_PORT": str(s["viewer_port"]), "MISSION_CONTROL_PORT": str(s["control_port"]),
            "MISSION_CONTROL_STATE_DIR": s["control_state"], "MISSION_CONTROL_ROBOTS_DIR": robots, "MISSION_CONTROL_IMAGE_TAG": tag, "MISSION_CONTROL_UID": str(os.getuid()), "MISSION_CONTROL_GID": str(os.getgid()),
            "WORKSHOP_PORT": str(s["workshop_port"]), "WORKSHOP_IMAGE_TAG": tag, "WORKSHOP_UID": str(os.getuid()), "WORKSHOP_GID": str(os.getgid()), **(workshop_env or {}),
        }

    def base(self) -> list:
        return [*docker_cli(self.s.get("context")), "compose", "-p", self.s["project"], "-f", str(self.tree / "compose.yml" if self.tree else "<tree>/compose.yml"),
                "-f", str(self.overlay_file or "<overlay>")]

    def show(self, *args) -> str:
        return "  $ " + " ".join(f"{k}={v}" for k, v in sorted(self.env.items()) if k in ("OBSERVATORY_IMAGE_TAG", "MISSION_CONTROL_ROBOTS_DIR")) + " " + " ".join([*self.base(), *args])

    def do(self, *args, **kw):
        return run([*self.base(), *args], env=self.env, **kw)


def solo_running(project: str, context: str | None = None) -> list:
    p = subprocess.run([*docker_cli(context), "ps", "-q", "--filter", f"label=com.docker.compose.project={project}"], text=True, capture_output=True)
    return p.stdout.split() if p.returncode == 0 else []


def profile_store(inst) -> Path | None:
    """The profile store the installation names (runfile's profilestore: <state>/profiles); None without an installation or a `state`."""
    return Path(inst.state) / "profiles" if inst is not None and inst.state else None


def tree_has_workshop(sha: str, repo: Path = REPO) -> bool:
    """Whether the commit has the Workshop's compose file: a rollback to one before it deploys the two apps it has (the overlay would name a service its files lack)."""
    return subprocess.run(["git", "-C", str(repo), "cat-file", "-e", f"{sha}:apps/workshop/compose.yml"], capture_output=True).returncode == 0


def plan(s: dict, sha: str, create: bool, workshop: bool = True, recorded=()) -> dict:
    """Everything the deploy would use, worked out from the installation file and the state folder; `create` makes the store folder and the Workshop's state folder first.
    `workshop` False: the commit has none. `recorded`: the hosts the state recorded (a rollback)."""
    inst, notes = None, []
    ipath = Path(s["installation"])
    if s["installation"] != "none":
        try:
            inst = inst_mod.load(ipath, required=False)
        except inst_mod.InstallationError as exc:
            raise DeployError(str(exc)) from None
        if inst is None:
            notes.append(f"no installation file {ipath}: Mission Control gets none, so a robot that points at a profile cannot load; only the fake robot runs")
    wmounts, wnotes, wstate, wcat, wwhy, hosts, wenv = None, [], None, None, None, [], {}
    if workshop:
        wmounts, wnotes, wstate, wcat, wwhy = workshop_mounts(inst, create)
        hosts = hosts_of(s, inst, recorded)
        wenv = {"WORKSHOP_STATE_DIR": str(wstate), "WORKSHOP_CATALOG_DIR": str(wcat)}
    mounts, mnotes = installation_mounts(inst, create) if inst else ([], [])
    if (rm := resolver_mount()) is not None:
        mounts = [*mounts, rm]
    scope, snote = pick_scope(s["tokens"], Path(s["control_state"]))
    tag, tree = sha[:12], tree_of(s, sha)
    ov_file = Path(s["deploy_state"]) / s["project"] / f"overlay-{tag}.yml"
    return {"inst": inst, "ipath": ipath, "notes": notes + mnotes + wnotes, "scope": scope, "snote": snote, "tag": tag, "tree": tree, "ov_file": ov_file,
            "workshop": workshop, "hosts": hosts if workshop else None, "wstate": wstate, "wcatalog": wcat, "wwhy": wwhy,
            "text": overlay(s, inst, tree, mounts, scope, wmounts, hosts, wcat), "compose": Compose(s, tree, ov_file, tag, scope, wenv)}


def deploy(s: dict, sha: str, dry: bool, browser: bool = True, verb: str = "deploy", one_origin: bool = True) -> bool:
    say(f"project: {s['project']}" + ("   (the deployed stack's name)" if s["project"] == DEFAULTS["project"] else ""))
    if s["solo_project"] == s["project"]:
        raise DeployError("--solo-project is the project being deployed")
    workshop = verb != "rollback" or tree_has_workshop(sha)
    recorded = read_state(s).get("hosts") if verb == "rollback" else None
    recorded = [] if recorded in (None, "none") else recorded
    pl = plan(s, sha, create=False, workshop=workshop, recorded=recorded)
    c, tag, tree, ov_file = pl["compose"], pl["tag"], pl["tree"], pl["ov_file"]
    say(f"{verb}: commit {sha}  tag {tag}  tree {tree}" + ("" if one_origin else "   (the smoke leaves out the one origin: the commit may predate it)"))
    say(f"  the Observatory 127.0.0.1:{s['viewer_port']}  Mission Control 127.0.0.1:{s['control_port']} (also at /control/ of the Observatory's)")
    if workshop:
        names = [*loopback_names(s["viewer_port"]), *pl["hosts"]]
        say(f"  the Workshop 127.0.0.1:{s['workshop_port']} (also at /workshop/ of the Observatory's, which answers to Host: {', '.join(names)}; recorded as {', '.join(pl['hosts']) or 'none'})")
        say(f"  workshop state {pl['wstate']}  private catalog {pl['wcatalog']} ({pl['wwhy']})  other catalogs {', '.join(map(str, pl['inst'].catalogs)) or 'none'}")
        if not pl["hosts"]:
            say(f"  WARNING no host name beyond loopback (the installation's `observatory` URL names none, no --host-name): /workshop/ answers only at 127.0.0.1:{s['viewer_port']} and localhost:{s['viewer_port']}, "
                f"not at the address a browser elsewhere uses. Name it: --host-name NAME:PORT")
    else:
        say("  this commit has no Workshop: the overlay and the smoke leave it out")
    say(f"  data {s['data']} (read only)  index folder {s['index_dir']}  control state {s['control_state']}  robots (the Observatory's) {s['robots_dir']}")
    say(f"  installation {pl['ipath'] if pl['inst'] else 'none'}  robot files {c.env['MISSION_CONTROL_ROBOTS_DIR']}")
    say(f"  {pl['snote']}")
    for n in pl["notes"]:
        say(f"  NOTE {n}")
    if dry:
        running = solo_running(s["solo_project"], s.get("context"))
        say("DRY RUN: nothing below is done.")
        say(f"--- the overlay, {ov_file}:\n{pl['text']}---")
        say(f"would: export {sha[:12]} with `git archive` into {tree} (kept)" + ("   [already there: reused]" if tree.exists() else ""))
        say("would: write the overlay above; mkdir -p the data, state and profile store folders and the folders the host services keep their gates' sockets in (mounted whether the robot is up or not) that are missing, and the Workshop's state folder")
        say(c.show("config", "-q"))
        say(c.show("build"))
        say(f"would: take down the solo project {s['solo_project']!r} " + (f"(running now: {len(running)} container(s))" if running else "(not running now: nothing to take down)"))
        say("  $ " + " ".join([*docker_cli(s.get("context")), "compose", "-p", s["solo_project"], "down"]) + "   (only when it runs)")
        store = profile_store(pl["inst"])
        say(f"would: copy the control state's sqlite and the Observatory's index (sqlite backup, consistent)" + (f" and the profile store {store}" if store else "")
            + f" to {backup_dir(s, (read_state(s).get('current') or {}).get('sha', 'unrecorded'))} before the new containers start"
            + (" (the profile store's copy is never put back: a rollback does not restore it)" if store else "")
            + (f"; then stop the stack and restore the copy of {sha[:12]} ({backup_dir(s, sha)}) if there is one, saying what that drops" if verb == "rollback" else ""))
        say(c.show("up", "-d", "--wait", "--wait-timeout", str(WAIT_S)))
        say(f"would: record {sha} as current in {state_file(s)} (the one before it is kept for `rollback`)")
        say("would: run the smoke" + (" (without the browser)" if not browser else "") + f": health of the apps, /lib/, " + ("the Observatory's health listing `alive`, /workshop/ through the Observatory for each host name above and a foreign Host, " if workshop else "") + f"the pages in Chromium ({REPO / 'scripts' / 'smoke_pages.py'})")
        say("DRY RUN END: nothing was changed.")
        return True
    lock = Path(s["deploy_state"]) / ".lock"
    lock.parent.mkdir(parents=True, exist_ok=True)
    with open(lock, "w") as lf:
        try:
            fcntl.flock(lf, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            raise DeployError(f"another deploy is running ({lock})") from None
        for d in (s["data"] + "/runs", s["data"] + "/scenes", s["data"] + "/evaluations", s["index_dir"], s["control_state"]):
            Path(d).mkdir(parents=True, exist_ok=True)
        pl = plan(s, sha, create=True, workshop=workshop, recorded=recorded)
        c = pl["compose"]
        c.tree = export_tree(s, sha)
        ov_file.parent.mkdir(parents=True, exist_ok=True)
        ov_file.write_text(pl["text"])
        c.do("config", "-q")
        c.do("build")
        if solo_running(s["solo_project"], s.get("context")):
            say(f"the solo project {s['solo_project']!r} is running: taking it down (its image and state folder stay)")
            run([*docker_cli(s.get("context")), "compose", "-p", s["solo_project"], "down"])
        keep_and_restore(s, sha, verb, c, profile_store(pl["inst"]))
        c.do("up", "-d", "--wait", "--wait-timeout", str(WAIT_S))
        write_state(s, sha, tag, c.tree, hosts=pl["hosts"])
        say(f"recorded: {state_file(s)}" + (f" (Workshop hosts: {', '.join(pl['hosts']) or 'none'})" if workshop else ""))
    ok = smoke(s, browser, one_origin=one_origin, expect_scope=pl["scope"], hosts=pl["hosts"])
    say(f"{verb.upper()} {'PASS' if ok else 'FAIL'} commit {sha[:12]} project {s['project']}"
        + ("" if ok else ": the stack is up and recorded; `scripts/deploy.py rollback` returns to the one before it"))
    return ok


def cmd_up(a, s) -> bool:
    if not a.commit:
        raise DeployError("up needs --commit: a deploy names what it deploys (a sha or a ref)")
    return deploy(s, resolve_commit(a.commit), a.dry_run, not a.no_browser)


def cmd_record(a, s) -> bool:
    """Say what runs now was built from this commit, so that the first deploy has something to roll back to. Touches no container."""
    if not a.commit:
        raise DeployError("record needs --commit: the commit what runs now was built from")
    sha = resolve_commit(a.commit)
    say(f"project: {s['project']}")
    if a.dry_run:
        say(f"DRY RUN: would record {sha} as current in {state_file(s)}")
        return True
    write_state(s, sha, "local", tree_of(s, sha))
    say(f"recorded {sha[:12]} as what runs in {s['project']}: {state_file(s)}")
    return True


def cmd_rollback(a, s) -> bool:
    st = read_state(s)
    prev, cur = st.get("previous"), st.get("current")
    if not prev:
        raise DeployError(f"no previous deployment is recorded in {state_file(s)}"
                          + (f" (current: {cur['sha'][:12]}). To record what ran before this script, deploy that commit by name: up --commit <sha>" if cur else ""))
    return deploy(s, prev["sha"], a.dry_run, not a.no_browser, verb="rollback", one_origin=False)


def cmd_smoke(a, s) -> bool:
    """The smoke of what runs now. The Workshop's checks use the hosts the last deploy recorded, with the installation's and any --host-name; none recorded (a stack
    deployed before the Workshop, or no record here): they are left out, and it is said."""
    try:
        rec = read_state(s).get("hosts")
    except DeployError:
        rec = None
    if rec is None:
        say("no Workshop is recorded as deployed here: its checks are left out")
        return smoke(s, not a.no_browser)
    inst = None
    if s["installation"] != "none":
        try:
            inst = inst_mod.load(Path(s["installation"]), required=False)
        except inst_mod.InstallationError:
            inst = None
    return smoke(s, not a.no_browser, hosts=hosts_of(s, inst, [] if rec == "none" else rec))


def cmd_status(a, s) -> bool:
    say(f"project {s['project']}  state file {state_file(s)}")
    st = read_state(s)
    say(json.dumps({k: st.get(k) for k in ("current", "previous")}, indent=2) if st else "nothing recorded")
    running = subprocess.run([*docker_cli(s.get("context")), "ps", "--filter", f"label=com.docker.compose.project={s['project']}", "--format", "{{.Names}}  {{.Image}}  {{.Status}}"],
                             text=True, capture_output=True).stdout
    say(running.strip() or "no container of this project is running")
    return True


def parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="deploy.py", description=__doc__.split("\n\n")[0], formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("command", choices=("up", "rollback", "record", "smoke", "status"))
    p.add_argument("--commit", help="the commit to deploy: a sha or a ref (up, record; rollback takes the recorded previous one)")
    p.add_argument("--dry-run", action="store_true", help="print what would be done, and do none of it")
    p.add_argument("--no-browser", action="store_true", help="the smoke without Chromium (it then needs no uv and no Observatory environment)")
    p.add_argument("--context", help="run every docker and docker compose call against this Docker context (docker --context NAME ...); default: none, the CLI's own")
    p.add_argument("--project", help=f"the compose project (default {DEFAULTS['project']})")
    p.add_argument("--solo-project", help=f"the solo Observatory project to take down when it runs (default {DEFAULTS['solo_project']})")
    p.add_argument("--viewer-port", type=int, help=f"the Observatory's port (default {DEFAULTS['viewer_port']})")
    p.add_argument("--control-port", type=int, help=f"Mission Control's port (default {DEFAULTS['control_port']})")
    p.add_argument("--workshop-port", type=int, help=f"the Workshop's port (default {DEFAULTS['workshop_port']})")
    p.add_argument("--host-name", action="append", type=host_name, metavar="NAME:PORT",
                   help="a host:port the Observatory's /workshop/ answers to besides loopback and the installation's `observatory` URL (the address a browser elsewhere reaches the Observatory at); repeatable")
    p.add_argument("--data", help="the lab's data folder, mounted read only (default: the installation's `data`)")
    p.add_argument("--index-dir", "--viewer-state", dest="index_dir", help="the folder of the Observatory's index, the one index (default: the installation's `index`'s folder, else <data>/index)")
    p.add_argument("--control-state", help="Mission Control's state folder (default: <data>/state/control)")
    p.add_argument("--deploy-state", help="where the trees and the record of what is deployed live (default: <data>/state/deploy)")
    p.add_argument("--installation", help=f"this machine's installation file, or none (default {DEFAULTS['installation']})")
    p.add_argument("--robots-dir", help="the robots' descriptions and meshes the Observatory mounts (default: robots/ of the checkout this script is in)")
    p.add_argument("--control-robots", help="Mission Control's robot files (default: apps/mission-control/robots.example of the commit: the fake robot)")
    p.add_argument("--tokens", choices=("auto", "actions", "all", "off"), default="auto",
                   help="auto: tokens for actions when a token exists, else none and a warning (default); actions, all, off: as named")
    return p


def main(argv=None) -> int:
    a = parser().parse_args(argv)
    env_ctx = os.environ.get("DOCKER_CONTEXT")
    if a.context and env_ctx and env_ctx != a.context:
        say(f"deploy.py: DOCKER_CONTEXT is {env_ctx!r} but --context is {a.context!r}: they must agree (unset one, or make them equal)")
        return 2
    s = settings_of(a)
    try:
        ok = {"up": cmd_up, "rollback": cmd_rollback, "record": cmd_record, "smoke": cmd_smoke, "status": cmd_status}[a.command](a, s)
    except DeployError as exc:
        say(f"deploy.py: {exc}")
        return 2
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
