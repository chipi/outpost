"""What a recipe can see (RFC-0057 step 5, the operator's order of 2026-12-27: "it should be contained what that user has access to ... pretty specific what that user needs").

Closed by default, open only a named list. Everything the run-as user runs for a job runs inside bubblewrap (`/usr/bin/bwrap`), started by the sudo prefix. This module is the one place
that builds the argv, and it is pure: the host's own layout comes in as a `Host`, and nothing here runs a program (launcher.py does, and probes that the sandbox holds).

    recipe view    (the recipe and the smoke)   no network at all, the host's loopback included. Read-only: /usr and the symlinks the host has at its root, the entry's python tree,
                   this job's `inputs`. Writable: this job's `src` and `home`, a private /tmp (a tmpfs), the private /dev/shm of /dev; the root itself is remounted read-only. A private /proc, a minimal /dev with its own /dev/shm. Nothing of /etc, nothing of /sys, nothing of /usr/local unless the python's own folder is there; no new user namespace (--disable-userns).
    checkout view  (git, no recipe code)        the network, plus the CA certificates and the resolver file; `src` writable, `home` read-only, no `inputs`; a `file` repository is
                                                bound read-only at its own path.

Stopping: `kill -TERM -- -1` as the user reaches bwrap and the recipe alike. The outer sh ignores SIGTERM before it execs bwrap (an ignored signal survives exec), so bwrap, and its
pid 1, outlive the TERM; `env --default-signal=TERM` inside puts the default back, so the recipe, and what it starts, get the TERM as they always did and can save a checkpoint. The
KILL after the grace period ends all of it. There is no --die-with-parent: a live job must survive a restart of the service.

GPU access is not built. `View.devices` is the one place: the entry's accelerator would name the device nodes bound there. Standard library only."""

import os
import re
from dataclasses import dataclass

BWRAP = "/usr/bin/bwrap"
SH = "/bin/sh"
ENV = "/usr/bin/env"
CHECKOUT, RECIPE = "checkout", "recipe"
ROOT_LINKS = ("/bin", "/sbin", "/lib", "/lib64")
WHOLE_LOCAL = ("/usr/local", "/usr/local/bin", "/usr/local/sbin", "/usr/local/lib", "/usr/local/libexec", "/usr/local/share", "/usr/local/etc")
ETC_CHECKOUT = ("/etc/ssl", "/etc/ca-certificates", "/etc/hosts", "/etc/nsswitch.conf")
RESOLV = "/etc/resolv.conf"
NEVER = ("/home", "/root", "/tmp", "/run", "/srv", "/mnt", "/media", "/work", "/proc", "/dev", "/sys", "/boot", "/etc")
# an ignored signal survives exec: bwrap and its pid 1 do not die of the TERM that `kill -TERM -- -1` sends the whole user
OUTER = 'trap "" TERM; exec "$@"'


class Refused(Exception):
    """A view that must not be built (a tree that would expose a home or `/`, a relative path); the entry cannot run a job."""


@dataclass(frozen=True)
class Host:
    links: tuple = ()           # (name, target) the host has as symlinks at its root: made as the same symlinks
    binds: tuple = ()           # root folders the host has that are not links: bound read-only as they are
    etc: tuple = ()             # (source, destination) the checkout needs: the CA certificates, the resolver file
    usr_local: bool = False     # the host has a real /usr/local (the operator's own scripts): it is hidden behind an empty read-only mount


@dataclass(frozen=True)
class View:
    phase: str
    src: str
    home: str
    tree: tuple
    inputs: str | None = None
    repo: str | None = None
    devices: tuple = ()         # GPU: not built; the entry's accelerator would name the nodes here


def host_layout(root: str = "/") -> Host:
    """What this machine has at its root and under /etc that the views name (the only part of this module that reads the disk)."""
    links, binds, etc = [], [], []
    for name in ROOT_LINKS:
        path = os.path.join(root, name.lstrip("/"))
        if os.path.islink(path):
            links.append((name, os.readlink(path)))
        elif os.path.isdir(path):
            binds.append(name)
    for name in ETC_CHECKOUT:
        path = os.path.join(root, name.lstrip("/"))
        if os.path.exists(path):
            etc.append((os.path.realpath(path), name))
    resolv = os.path.join(root, RESOLV.lstrip("/"))
    if os.path.exists(resolv):
        etc.append((os.path.realpath(resolv), RESOLV))
    local = os.path.join(root, "usr/local")
    return Host(tuple(links), tuple(binds), tuple(etc), os.path.isdir(local) and not os.path.islink(local))


def _under(path: str, base: str) -> bool:
    return path == base or path.startswith(base.rstrip("/") + "/")


def _chain(path: str) -> tuple:
    """(the folders that hold a symlink met on the way to `path`, the real file): each such folder must be visible for the link to be followed."""
    holders, hops, cur = set(), 0, os.path.abspath(path)
    while True:
        parts, built = cur.split("/")[1:], "/"
        for i, part in enumerate(parts):
            nxt = os.path.join(built, part)
            if os.path.islink(nxt):
                hops += 1
                if hops > 40:
                    raise Refused(f"too many symbolic links on the way to {path}")
                holders.add(built)
                cur = os.path.normpath(os.path.join(built, os.readlink(nxt), *parts[i + 1:]))
                break
            built = nxt
        else:
            return holders, cur


def python_tree(python: str, homes=(), keep_out=(), never=NEVER) -> tuple:
    """The folders that must be visible for `python` to run, as few and as narrow as the files allow: the venv it sits in (when it has a pyvenv.cfg), the install its link leads to, and
    the folder of every link met on the way. Under /usr nothing more is bound. Refused when a folder would be `/`, a top-level folder, a home (`homes`: the home folders of the
    machine's users), a folder that holds or sits inside one of `keep_out` (the work folder, the state, the data folder, the installation's and the keys' folders; links are resolved on both sides): a recipe is never shown a person's files."""
    if not os.path.isabs(python):
        raise Refused(f"the python {python!r} must be an absolute path")
    holders, real = _chain(python)
    dirs = set(holders)
    bindir = os.path.dirname(python)
    if os.path.basename(bindir) == "bin" and os.path.isfile(os.path.join(os.path.dirname(bindir), "pyvenv.cfg")):
        dirs.add(os.path.dirname(bindir))
    rdir = os.path.dirname(real)
    dirs.add(os.path.dirname(rdir) if os.path.basename(rdir) == "bin" else rdir)
    dirs.add(os.path.dirname(python))
    dirs = {d for d in (os.path.normpath(d) for d in dirs) if not _under(d, "/usr") or _under(d, "/usr/local")}
    keep = [os.path.realpath(p) for p in keep_out] + [os.path.realpath(h) for h in homes if h and h not in ("/", "/nonexistent") and not _under(h, "/usr")]
    for d in sorted(dirs):
        refuse_dir(d, keep, never)
        if os.path.realpath(d) != d:
            refuse_dir(os.path.realpath(d), keep, never)
    return tuple(sorted(d for d in dirs if not any(o != d and _under(d, o) for o in dirs)))


def refuse_dir(d: str, keep=(), never=NEVER) -> None:
    if d in WHOLE_LOCAL:
        raise Refused(f"the python tree {d} would show all of /usr/local (the operator's own scripts live there): put the python in a folder of its own, such as /var/lib/outpost-python")
    if d == "/" or d.count("/") <= 1:
        raise Refused(f"the python tree {d} is a top-level folder: a recipe is shown only the folder its python needs, never `/` or a whole system folder")
    for top in never:
        if _under(d, top):
            raise Refused(f"the python tree {d} is inside {top}: a recipe is never shown a home, /tmp or a work area (put the python in a folder of its own, such as /var/lib/outpost-python)")
    for k in keep:
        if _under(d, k) or _under(k, d):
            raise Refused(f"the python tree {d} would expose {k} (a home, the work folder or the state): the python must sit in a folder of its own")


def _need_abs(*paths):
    for p in paths:
        if not isinstance(p, str) or not os.path.isabs(p) or p != os.path.normpath(p) or ".." in p.split("/"):
            raise Refused(f"{p!r} is not a clean absolute path")


def repo_path(repo: str) -> str | None:
    """The folder a `file` repository is at (a path or a file:// URL), or None for a URL that is fetched over https."""
    if repo.startswith("file://"):
        return repo[len("file://"):]
    return repo if repo.startswith("/") else None


def argv(view: View, host: Host, cmd: list, bwrap: str = BWRAP) -> list:
    """The argv that runs `cmd` in `view`: sh (ignoring TERM), bwrap, its options, then `env --default-signal=TERM cmd`. Pure."""
    if view.phase not in (CHECKOUT, RECIPE):
        raise Refused(f"{view.phase!r} is not a view")
    _need_abs(view.src, view.home, *view.tree, *view.devices, *( [view.inputs] if view.inputs else []), *([view.repo] if view.repo else []))
    for d in view.tree:
        if d == "/" or d.count("/") <= 1 or d in WHOLE_LOCAL:
            raise Refused(f"the python tree {d} is a top-level folder or all of /usr/local")
    out = [SH, "-c", OUTER, "sandbox", bwrap, "--unshare-user", "--disable-userns", "--unshare-ipc", "--unshare-pid", "--unshare-uts", "--unshare-cgroup-try", "--new-session", "--clearenv", "--cap-drop", "ALL"]
    if view.phase == RECIPE:
        out.append("--unshare-net")
    out += ["--ro-bind", "/usr", "/usr"]
    if host.usr_local:
        out += ["--tmpfs", "/usr/local"]      # empty, and read-only at the end: only a python tree that really lives under it is bound back
    for name, target in host.links:
        out += ["--symlink", target, name]
    for name in host.binds:
        out += ["--ro-bind", name, name]
    for d in view.tree:
        out += ["--ro-bind", d, d]
    if view.phase == CHECKOUT:
        for source, dest in host.etc:
            out += ["--ro-bind", source, dest]
        if view.repo:
            out += ["--ro-bind", view.repo, view.repo]
    out += ["--proc", "/proc", "--dev", "/dev", "--tmpfs", "/tmp"]
    for node in view.devices:
        out += ["--dev-bind", node, node]
    out += ["--bind", view.src, view.src, "--bind" if view.phase == RECIPE else "--ro-bind", view.home, view.home]
    if view.phase == RECIPE and view.inputs:
        out += ["--ro-bind", view.inputs, view.inputs]
    if host.usr_local:
        out += ["--remount-ro", "/usr/local"]
    out += ["--remount-ro", "/"]      # the root tmpfs holds only the folders the binds run through: nothing is writable there
    return out + ["--", ENV, "--default-signal=TERM", *cmd]


def repo_refusal(path: str, keep_out=(), work: str | None = None) -> str | None:
    """Why a `file` repository at `path` must not be bound into the checkout, or None. The checkout view shows that one path read-only; it must not be `/`, a top-level folder, a folder that
    holds or sits inside one of `keep_out` (the state, the key folders), nor the work folder or a job folder in it (the 64-hex folders the service makes), and it must be a git repository
    (a worktree with a .git, or a bare one). A repository elsewhere in the work folder (the guide's repos/) is allowed. Links are resolved on both sides."""
    real = os.path.realpath(path)
    if real == "/" or real.count("/") <= 1:
        return f"the repository {path} is `/` or a top-level folder: the checkout is shown one repository, never a whole system folder"
    for k in (os.path.realpath(k) for k in keep_out):
        if _under(real, k) or _under(k, real):
            return f"the repository {path} holds or sits inside {k} (the service's state or a key folder)"
    if work:
        w = os.path.realpath(work)
        if _under(w, real):
            return f"the repository {path} is the work folder or holds it: it would show every job"
        if _under(real, w) and re.fullmatch(r"[0-9a-f]{64}", real[len(w):].lstrip("/").split("/")[0]):
            return f"the repository {path} is inside a job folder of the work folder"
    if not (os.path.isdir(os.path.join(real, ".git")) or (os.path.isfile(os.path.join(real, "HEAD")) and os.path.isdir(os.path.join(real, "objects")))):
        return f"{path} is not a git repository (no .git folder, nor a bare repository's HEAD and objects)"
    return None
