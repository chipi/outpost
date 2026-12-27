# Train on this machine as another user

A `local` trainer runs a recipe on this machine. It runs it as **a user made for nothing else**,
so the recipe cannot read your keys or write your folders. This guide takes you from nothing to
one real training run of the lab's own tiny example recipe, seen in the Observatory: the one-time
set-up as root, the checks, one job from the Training panel to the Observatory, and the undo.
You run every root command yourself. The lab never does, and it calls `sudo` only when a job is
sent.

**What has been run, and what has not (2026-12-27).** The set-up script was run for real on a
Linux machine on 2026-12-27 (the user, the folders and the sudoers rule were made and checked), and
`make test-trainhost-user` (section 10) passed there: a real `sudo -n -u`, the managed python under
`/var/lib/outpost-python`, the checkout of a repository the operator owns, a public https
repository reached from the checkout, the recipe's containment from inside, the stop paths, a
restart of
the service. **Not run:** a whole job from Mission Control's page to the Observatory (sections 6 to
9,
by hand), macOS (there is no bubblewrap there, so a local entry is unreachable), and a GPU (not
built). If a step here fails, that is news: say what it printed.

## 1. What this gives you and what it does not

The trainer service (`outpost-train serve`) stays yours and keeps the approval key and the import
key. For each job it makes a work folder, then runs the checkout and the recipe as the entry's
`run_as` user through `/usr/bin/sudo -n -u <run_as> --`. When a job stops, it stops every process
that user has, so a recipe that detached a child does not outlive it.

The recipe and its checkout also run inside **bubblewrap** (`bwrap`, which the machine needs: on
Debian and Ubuntu `sudo apt install bubblewrap`, on Arch `pacman -S bubblewrap`; user namespaces must
be on). **Closed by default, open only a named list.** A recipe (and its smoke) can reach exactly:

- read-only: `/usr`, the python's own folders (here `/var/lib/outpost-python/venv` and
  `/var/lib/outpost-python/python`) and this job's `inputs`;
- writable: this job's `src` and `home`, a private empty `/tmp`, and a private `/dev/shm`;
- its own `/proc` (only its own processes) and a minimal `/dev`;
- **no network at all**, loopback included.

It cannot make a user namespace of its own, and `/usr/local` (your own scripts) is empty to it. It
cannot see `/home`, `/work`, `/root`, `/run`, any of `/etc`, `/sys`, the work folder, the other
jobs, the
service's state and keys, or the docker socket. The checkout (git, no recipe code) has **the host's
network**: an
`https://` URL that names this machine or a host on your private network is contacted from here, and
the URL is in the request you approve, so read it. It has the CA certificates and the resolver file,
and writes only `src`. If bubblewrap is missing or
the sandbox does not hold, the trainer is `unreachable` and a submit is refused, saying why. The
exact list and how a stop works with it are in `libs/trainhost/CONTRACT.md`.

It closes: the recipe reading `approval_key_file`, `import_key_file` and your ssh keys, and
writing the service's own job files, status and exit codes; the network, loopback services
included; every file but the list above.

It does **not** close:

- the CPU, the memory (the `/tmp` is memory), the disk and the number of processes: there is no limit
  but `max_runtime`, and there is no seccomp filter;
- `/etc` and `/sys` are not there, so a recipe that reads either will not find it;
- the kernel: this is a namespace sandbox, not a virtual machine;
- the recipe's own word: `smoke.json` and what it prints are its own;
- the sudoers rule below, which lets your login run any command as that one user.

macOS is not verified. The root steps are for Linux.

**Which repositories clone.** The checkout is made by that user with git's prompts off and only
`file` and `https` allowed, and it has no ssh keys. So a recipe's repository must be a **public
https** one, or the absolute path of a repository on this machine. A repository under your home
fails (the user cannot read your home), and so does a private one (git cannot ask for a password):
the job ends `failed` with "could not clone the repository" and the log says why. To use a private
repository, make a bare copy in a folder the user can read and name that path as `repo` (section 9
shows one). A path is bound read-only into the checkout, and git is told to trust exactly it (you own
it, the user does not).

**Never run git as yourself inside a job's `src`.** The recipe writes that folder, so it can plant
a `.git/config` that runs a program as whoever runs git there. The service never does. To look at a
checkout with git, copy `src` out first and read the copy.

## 0. Before you start

You need Linux, a login that can use `sudo`, `git` (2.38 or later), `bwrap` (bubblewrap) and
[`uv`](https://docs.astral.sh/uv/), and
a checkout of this repository in which the commit you are on is **pushed** (the trainer clones it
from GitHub) and contains `libs/trainhost/example`. Check, and remember where you are:

```sh
git --version && uv --version && bwrap --version
git branch -r --contains HEAD
test -f libs/trainhost/example/train.py && export LAB="$(pwd)" && echo "the repository is $LAB"
```

The second command must list at least one remote branch. Every command below says its folder and
uses `$LAB`, so paste them in the same terminal (or run the `export` again). Then make the
projects' environments once, from `$LAB`:

```sh
cd "$LAB" && make sync-libs sync-trainhost sync-mission-control sync-observatory
```

## 2. Make the user, the work folder and the sudoers rule

From **your own login** (not a root shell), look at what it will do, then do it:

```sh
sudo sh "$LAB/libs/trainhost/setup/make-user.sh" --dry-run
sudo sh "$LAB/libs/trainhost/setup/make-user.sh"
```

The script takes your name from `SUDO_USER` and stops if that is empty or `root`. It stops at the
first step that fails, checks each step after it, is safe to run twice, and prints what it made
and what it left. It makes:

- the user and group `outpost-train` (home `/var/lib/outpost-train`, no login shell);
- `/var/lib/outpost-train`, yours, group `outpost-train`, mode **3770**: the group can write (the
  recipe's user makes its checkout there), the sticky bit stops that user removing or swapping
  what the service makes, others get nothing. The service refuses a job if the mode is anything
  else;
- `/var/lib/outpost-python`, yours, group `outpost-train`, mode 2750: readable, not writable, by
  the user;
- `/etc/sudoers.d/outpost-train`: your login may run any command as `outpost-train`, without a
  password, and as no one else. That is root-equivalent over that one user, which owns nothing of
  yours. The rule is first written to a draft and checked with `visudo -cf` on a line of its
  own, so a rule that does not parse never reaches `/etc/sudoers.d`.

## 3. A python that user can run, with the packages

The user cannot use your home, so it needs a python in a folder of its own, outside every home.
Fill `/var/lib/outpost-python` as **yourself** (not root). The first block makes a python that uv
downloads there and a venv on it; the second installs what the recipe's lock names (the example
needs nothing, so it installs nothing); the third lets the user read it and runs it as that user,
from `/`, the way a job will. The `chmod` of that block is run with `sudo`, on purpose: the folder
is group `outpost-train` with the setgid bit (2750), and a `chmod` by you, who are not in that group,
silently clears the bit (the kernel does it; observed 2026-12-27: 2750 became 750, and a file added
afterwards was yours, in your group, unreadable by the user). Under `sudo` the bit stays, and the
`chgrp` makes what you just made the user's group:

```sh
export UV_PYTHON_INSTALL_DIR=/var/lib/outpost-python/python
uv venv --managed-python --python 3.12 /var/lib/outpost-python/venv
cd "$LAB/libs/trainhost/example"
UV_PROJECT_ENVIRONMENT=/var/lib/outpost-python/venv uv sync --frozen --no-install-project
sudo chgrp -R outpost-train /var/lib/outpost-python
sudo chmod -R o-rwx,g+rX /var/lib/outpost-python
sudo find /var/lib/outpost-python -type d -exec chmod g+s {} +
stat -c '%a %U:%G' /var/lib/outpost-python
cd / && sudo -n -u outpost-train /var/lib/outpost-python/venv/bin/python -c 'import json, sys; print(sys.version)'
```

The `stat` must print `2750 <you>:outpost-train`; the last command must print a version. If it says
a password is required, section 2 did not
finish. Whenever you add to the folder later (a package), run the same three `sudo` lines again.
The python's folders are the only part of it a recipe sees; a python that sits in a home is refused
when the trainer is checked. For a recipe that has packages, import one of them there instead of
`json` (for example
`import numpy`): that proves the user can read the venv. The example imports only the standard
library. The service installs nothing and makes no venv: this python is the entry's `python`.

## 4. Make the keys

```sh
mkdir -p ~/.config/outpost
cd "$LAB/libs/trainhost"
uv run outpost-train make-key ~/.config/outpost/approval.key
uv run outpost-train make-key ~/.config/outpost/import.key
```

Each file is random, mode 0600, never printed, and never written over a file that exists. The
approval key signs the approvals Mission Control makes and the service checks; the import key is
what the import asks for. They must be two different files.

## 5. Name it all in the installation file

If you have no `~/.config/outpost/installation.json`, this is a complete one for this guide
(it keeps the lab's data in `~/outpost-data`). If you have one, add the keys that are missing:

```sh
cat > ~/.config/outpost/installation.json <<'EOF'
{
  "installation": 1,
  "data": "~/outpost-data",
  "observatory": "http://127.0.0.1:8070",
  "approval_key_file": "~/.config/outpost/approval.key",
  "import_key_file": "~/.config/outpost/import.key",
  "train_service": "http://127.0.0.1:8090",
  "trainers": [
    {"name": "this-laptop", "kind": "local", "accelerator": "none", "memory_gb": 16,
     "run_as": "outpost-train", "python": "/var/lib/outpost-python/venv/bin/python",
     "work": "/var/lib/outpost-train"}
  ]
}
EOF
```

`run_as` and `python` are required, `work` defaults to the folder above, and `run_as` is unique
across entries. An entry with no `run_as` is refused when the file is read, and so is an
`approval_key_file` that is the `import_key_file`.

## 6. Make the approver token

Mission Control gives the go only to a token with the **approver** scope. Only this command on the
host grants it; no call over HTTP does, whoever asks. A process that runs as you can run it too,
so the token stops a script that is not you, not one that is:

```sh
cd "$LAB/apps/mission-control"
uv run mission-control token create --client operator --approver --out ~/.config/outpost/approver.token
```

The token goes to a new file of mode 0600 and is not printed. You paste its content into the
Access token box at the top of Mission Control's page, once per browser (`cat` the file).

## 7. Start the three services and check the trainer

In three terminals, each with `LAB` set:

```sh
cd "$LAB/libs/trainhost" && uv run outpost-train serve
cd "$LAB/apps/mission-control" && uv run mission-control serve --robots "$LAB/apps/mission-control/robots.example"
cd "$LAB/apps/observatory" && uv run observatory serve
```

Then, in a fourth:

```sh
cd "$LAB/libs/trainhost" && uv run outpost-train check this-laptop
```

It must say `this-laptop: reachable`. Otherwise it says why: the sudoers rule is missing, the
user's uid is yours or root's, the python does not run, the work folder is not writable by both of
you or its mode is not 3770, the user's home is not the work folder (a user such as `nobody` or a
person's login is refused), or `/bin/kill` is not allowed.

## 8. The example recipe

`libs/trainhost/example` is a recipe of the lab's own: `train.py` learns a line by gradient
descent in about two seconds with the standard library only, and writes what a result needs: a
small, valid ONNX model, its sidecar, `curves.json` and checkpoints. It saves and exits 0 when
stopped with SIGTERM. `smoke.py` is its smoke gate, and `uv.lock` its lock. Its model is not one to
run on a robot: it learns nothing about one. Any recipe of your own follows the same shape
(`libs/trainhost/CONTRACT.md`).

## 9. One job, from record to the Observatory

Make the job's spec from git (the commit, the repository's URL and the lock's hash are read, never
typed), then the job bundle:

```sh
cd "$LAB" && python3 libs/trainhost/example/make_spec.py --out ~/job1-spec.json
cd "$LAB/libs/learning" && uv run outpost-learn job make --spec ~/job1-spec.json --out ~/job1
```

`make_spec.py` refuses a commit that is on no remote branch and a folder with uncommitted
changes: the trainer clones the commit from the public repository. Then, in a browser, open
Mission Control (`http://127.0.0.1:8060`), paste the token from `~/.config/outpost/approver.token`
into the Access token box and press Use, open the **Training** panel, paste the content of
`~/job1/job.json` and press **Record the request**. The request shows the repository, entry,
arguments, inputs, limits, trainer, full commit, caps and window. Check them, then press
**Approve the submit**. The approval appears once in the page: copy it. Then:

```sh
cd "$LAB/libs/trainhost" && uv run outpost-train submit ~/job1
```

It asks for the approval on a hidden prompt (paste it, press Enter); it is never an argument. It
prints the job id and a `watch` line:

```sh
cd "$LAB/libs/trainhost" && uv run outpost-train watch JOB_ID
```

Use the id it printed in place of `JOB_ID`. `watch` follows the log to the end and exits 0 for
`done` or `stopped_with_checkpoint`. In the panel, press the state buttons for what happened (it
is up, running, finished) and then **Approve the fetch**; copy the approval and:

```sh
cd "$LAB/libs/trainhost" && uv run outpost-train fetch JOB_ID
```

It asks for the approval and prints the result bundle, then the exact import command, which you
can paste as printed (it changes into the runner's folder and runs it through uv). Run it first
without `--confirm`: it checks and writes nothing. Then run it with `--confirm`, which uses your
import key. Then open `http://127.0.0.1:8070/training`: the run and its curves are there. In the
panel, **Record the import** ties the two together. Last, remove the job's work folder:

```sh
cd "$LAB/libs/trainhost" && uv run outpost-train clean JOB_ID
```

`clean` refuses a live job and one whose result was never fetched unless you add `--force`.

A private repository: `git clone --bare URL /var/lib/outpost-train/repos/name.git` as you, then
`chmod -R g+rX,o+rX /var/lib/outpost-train/repos` and use `/var/lib/outpost-train/repos/name.git`
as `repo`. Whether git's ownership check lets the user clone a repository you own is checked by
the by-hand test (section 10).

## 10. Prove it with a real user

```sh
cd "$LAB" && RUN_AS=outpost-train WORK=/var/lib/outpost-train PYTHON=/var/lib/outpost-python/venv/bin/python make test-trainhost-user
```

It runs the real sudo, the real user and real signals, and is in no CI list. Among other things it
shows the recipe cannot open your key, that from inside a recipe your home, `/work`, `/root`, another
job, `/etc/shadow` and the docker socket are not there, that no loopback listener, no service of
yours and no outside address can be reached, that it can write `src`, `home` and `/tmp` only, that
multiprocessing's `spawn` with a Lock and a Queue and a shared library written under `home` or `/tmp`
work, that the checkout reaches a public https repository, that a detached child and a recipe
that ignores SIGTERM are stopped, that a recipe that saves on SIGTERM has saved, that a live job
survives a restart of the service, that the user-wide TERM and KILL leave your own processes alone,
and that git accepts a repository you own.

## 11. Undo it

First stop everything. The service leaves running jobs running when it stops, so cancel each
live job (`outpost-train cancel JOB_ID`), then stop `outpost-train serve`. **Fetch what you want
to keep before the next step: it deletes every work folder, results you never fetched included.**

```sh
sudo sh "$LAB/libs/trainhost/setup/make-user.sh" --undo
```

It stops if the user has processes, says what it will delete (the sudoers rule and the draft it
left in `/root`, the user and group, the work folder with every job in it, and the python folder),
and asks you to type `yes`. It copes with a half-made set-up and leaves your keys and the
installation file. Then take the entry's `run_as`, `python` and `work` keys out of the installation
file, or remove the entry: a local entry with no `run_as` is refused when the file is read.
