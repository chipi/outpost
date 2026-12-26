# Train on this machine as another user

A `local` trainer runs a recipe on this machine. It runs it as **a user made for nothing else**,
so the recipe cannot read your keys or write your folders. This guide takes you from nothing to
one real training run: the one-time set-up as root, the checks, one tiny job from the Training
panel to the Observatory, and the undo. You run every root command yourself. The lab never does,
and it calls `sudo` only when a job is sent.

## 1. What this gives you and what it does not

The trainer service (`outpost-train serve`) stays yours and keeps the approval key and the import
key. For each job it makes a work folder, then runs the checkout and the recipe as the entry's
`run_as` user through `/usr/bin/sudo -n -u <run_as> --`. When a job stops, it stops every process
that user has, so a recipe that detached a child does not outlive it.

It closes: the recipe reading `approval_key_file`, `import_key_file` and your ssh keys, and
writing the service's own job files, status and exit codes.

It does **not** close:

- the network, loopback services included (the proxy, a database on 127.0.0.1);
- files that anyone can read, `/tmp` among them, and the CPU and the disk;
- the recipe's own word: `smoke.json` and what it prints are its own;
- the sudoers rule below, which lets your login run any command as that one user.

macOS is not verified. The root steps below are for Linux.

**Which repositories clone.** The checkout is made by that user with git's prompts off and only
`file` and `https` allowed, and it has no ssh keys. So a recipe's repository must be a **public
https** one. A repository under your home fails (the user cannot read your home), and so does a
private one (git cannot ask for a password): the job ends `failed` with "could not clone the
repository" and the log says why. To use a private repository, make a bare copy in a folder the
user can read and name that path as `repo` (section 9 shows one).

## 2. Make the user, the work folder and the sudoers rule

Save this as `setup-outpost-train.sh` and run it **from your own login** with
`sudo sh -eu setup-outpost-train.sh`. It stops at the first thing that fails, and it stops at once
if `SUDO_USER` is empty (you ran it as root directly), so no name is ever guessed.

```sh
OP="${SUDO_USER:?run this with sudo from your own login: sudo sh -eu setup-outpost-train.sh}"
[ "$OP" != root ] || { echo "SUDO_USER is root: run it from your own login"; exit 1; }
useradd --system -U --no-create-home --home-dir /var/lib/outpost-train --shell /usr/bin/nologin outpost-train
install -d -o "$OP" -g outpost-train -m 3770 /var/lib/outpost-train
stat -c '%a %U:%G %n' /var/lib/outpost-train
install -d -o "$OP" -g outpost-train -m 2750 /var/lib/outpost-python
printf '%s ALL=(outpost-train) NOPASSWD: ALL\n' "$OP" > /root/outpost-train.sudoers
visudo -cf /root/outpost-train.sudoers && install -m 0440 /root/outpost-train.sudoers /etc/sudoers.d/outpost-train
echo "done: the user, /var/lib/outpost-train, /var/lib/outpost-python and /etc/sudoers.d/outpost-train"
```

What to see: the `stat` line must print `3770 <your login>:outpost-train /var/lib/outpost-train`.
The mode **3770** matters: the group can write (the recipe's user makes its checkout there), the
sticky bit stops that user removing or swapping what the service makes, and others get nothing.
The service refuses to run a job if the folder has any other mode.

The `visudo -cf FILE && install ...` line is one command: if the check fails, nothing is
installed. The rule lets your login run any command as `outpost-train`, without a password, and as
no one else. It is root-equivalent over that one user, which owns nothing of yours.

## 3. A python that user can run, with the packages

The user cannot use your home, so it needs a python in a folder of its own, outside every home.
`/var/lib/outpost-python` (made above) is owned by you and readable, not writable, by the user's
group. Fill it as **yourself** (not root), from the recipe's own checkout at the commit you will
train, so the packages are the ones its `uv.lock` names:

```sh
export UV_PYTHON_INSTALL_DIR=/var/lib/outpost-python/python
uv venv --python 3.12 /var/lib/outpost-python/venv
cd /path/to/your/checkout/of/the/recipe
UV_PROJECT_ENVIRONMENT=/var/lib/outpost-python/venv uv sync --frozen
chmod -R o-rwx,g+rX /var/lib/outpost-python
sudo -n -u outpost-train /var/lib/outpost-python/venv/bin/python -c 'import sys; print(sys.version)'
```

The last line must print a version. If it says a password is required, section 2 did not finish.
The service installs nothing and makes no venv: this python is the entry's `python`, and a
package the recipe imports that is not in it fails the job.

## 4. Make the keys

As yourself, from the repository:

```sh
mkdir -p ~/.config/outpost
cd libs/trainhost
uv run outpost-train make-key ~/.config/outpost/approval.key
uv run outpost-train make-key ~/.config/outpost/import.key
```

Each file is random, mode 0600, never printed, and never written over a file that exists. The
approval key signs the approvals Mission Control makes and the service checks; the import key is
what `outpost-runner model import --confirm` asks for. They must be two different files.

## 5. Name it all in the installation file

Add to `~/.config/outpost/installation.json` (keep what is there):

```json
"approval_key_file": "~/.config/outpost/approval.key",
"import_key_file": "~/.config/outpost/import.key",
"train_service": "http://127.0.0.1:8090",
"trainers": [
  {"name": "this-laptop", "kind": "local", "accelerator": "none", "memory_gb": 16,
   "run_as": "outpost-train", "python": "/var/lib/outpost-python/venv/bin/python",
   "work": "/var/lib/outpost-train"}
]
```

`run_as` and `python` are required, `work` defaults to the folder above, and `run_as` is unique
across entries. An entry with no `run_as` is refused when the file is read, and so is an
`approval_key_file` that is the `import_key_file`. The installation also needs `data` (and, for the
panel, `observatory`), as for everything else in the lab.

## 6. Make the approver token

Mission Control gives the go only to a token with the **approver** scope. Only this command on the
host grants it; no call over HTTP does, whoever asks. A process that runs as you can run it too, so
the token stops a script that is not you, not one that is:

```sh
cd apps/mission-control
uv run mission-control token create --client operator --approver --out ~/.config/outpost/approver.token
```

The token goes to a new file of mode 0600 and is not printed. You paste its content into the
Access token box at the top of Mission Control's page, once per browser.

## 7. Start the services and check the trainer

In three terminals: `uv run outpost-train serve` (from `libs/trainhost`), `uv run mission-control
serve` and `uv run observatory serve`, each as for the rest of the lab. Then:

```sh
cd libs/trainhost
uv run outpost-train check this-laptop
```

It must say `this-laptop: reachable`. Otherwise it says why: the sudoers rule is missing, the
user's uid is yours or root's, the python does not run, the work folder is not writable by both of
you or its mode is not 3770, the user's home is not the work folder (a user such as `nobody` or a
person's login is refused), or `/bin/kill` is not allowed.

## 8. The recipe

A recipe is a git repository with a Python script that trains and writes, into the job's
`out_dir`: `model_<N>.onnx`, `model_<N>.onnx.json` (the model's sidecar: `task`, `obs_layout`,
`policy_step_s`, `lateral_limit`, `robot`, `layer`), `curves.json`, and any `*.pt` checkpoint. It
needs a `uv.lock` (its sha256 is the job's `environment.lock_sha256`). Its arguments are the flags
the job's `args.template` names for the job's own fields, then `args.extra`. The reference is
`libs/trainhost/CONTRACT.md`; the tests' fake recipe is `libs/trainhost/tests/helpers.py`.

## 9. One job, from record to the Observatory

Write `spec.json` (the job, with `input_files` for any input), then make the job bundle:

```sh
cd libs/learning
uv run outpost-learn job make --spec spec.json --out ~/job1
```

Then, in Mission Control's Training panel: paste `~/job1/job.json` and press **Record the
request**. The request shows the repository, the entry, the arguments, the inputs, the limits, the
trainer, the full commit, the caps and the window. Check them, then press **Approve the submit**.
The approval token appears once in the page. Copy it, and from `libs/trainhost`:

```sh
uv run outpost-train submit ~/job1
uv run outpost-train watch JOB_ID
```

`submit` and `watch` print the job id; `submit` asks for the approval on a hidden prompt (or on
standard input when it is piped), never as an argument. `watch` follows the log to the end and
exits 0 for `done` or `stopped_with_checkpoint`. In the panel, give the request the states that
happened (or leave them), press **Approve the fetch** when the run has ended, and:

```sh
uv run outpost-train fetch JOB_ID
```

It asks for the fetch approval and prints the result bundle, then **the exact import command**.
Run it first without `--confirm` (it checks and writes nothing), then with it:

```sh
outpost-runner model import --bundle <the bundle it printed> --job JOB_ID --installation ~/.config/outpost/installation.json --key-file ~/.config/outpost/import.key
```

Last, add `--confirm` to import. The Observatory's `/training` page then shows the run and its
curves, and **Record the import** in the panel ties the two together. Remove the finished job's
work folder:

```sh
uv run outpost-train clean JOB_ID
```

`clean` refuses a live job and one whose result was never fetched unless you add `--force`.

A private repository: `git clone --bare URL /var/lib/outpost-train/repos/name.git` as you, then
`chmod -R g+rX,o+rX /var/lib/outpost-train/repos` and use `/var/lib/outpost-train/repos/name.git`
as `repo`. Whether git's ownership check lets the user clone a repository you own is checked by
the by-hand test (section 10).

## 10. Prove it with a real user

```sh
RUN_AS=outpost-train WORK=/var/lib/outpost-train PYTHON=/var/lib/outpost-python/venv/bin/python make test-trainhost-user
```

It runs the real sudo, the real user and real signals, and is in no CI list. Among other things it
shows the recipe cannot open your key, that a detached child and a recipe that ignores SIGTERM are
stopped, that a recipe that saves on SIGTERM has saved, that a live job survives a restart of the
service, that your own processes are untouched by the user-wide kill, and that git accepts a
repository you own.

## 11. Undo it

First stop everything. The service leaves running jobs running when it stops, so cancel each
live job (`outpost-train cancel JOB_ID`), then stop `outpost-train serve`. **Fetch what you want
to keep before the next step: it deletes every work folder, results you never fetched included.**

Save this as `undo-outpost-train.sh` and run it with `sudo sh -eu undo-outpost-train.sh`:

```sh
sudo -n -u outpost-train /bin/kill -KILL -- -1 || true
rm -f /etc/sudoers.d/outpost-train /root/outpost-train.sudoers
userdel outpost-train
rm -r /var/lib/outpost-train /var/lib/outpost-python
```

That removes the sudoers rule and the draft you wrote to `/root`, the user and its group, the work
folder with every job in it, and the python folder. It leaves your keys and the installation file.
Then take the entry's `run_as`, `python` and `work` keys out of the installation file, or remove
the entry: a local entry with no `run_as` is refused when the file is read.
