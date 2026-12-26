# Train on this machine as another user

A `local` trainer runs a recipe on this machine. It runs it as **a user made for nothing else**,
so the recipe cannot read your keys or write your folders. This guide is the one-time set-up, the
check, and the undo. You run the root commands: the lab never does, and it never calls `sudo`
until a job is sent.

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
- the recipe's own word: `smoke.json` and what it prints are its own.

macOS is not verified.

## 2. Make the user and the work folder

As root. Replace `<operator>` with your login name.

```sh
useradd --system --no-create-home --home-dir /var/lib/outpost-train --shell /usr/bin/nologin outpost-train
install -d -o <operator> -g outpost-train -m 2770 /var/lib/outpost-train
```

The folder is yours and the group `outpost-train` can write it; the service makes one folder per
job inside it. The user needs a python it can run. If the system python is enough, name it
(`/usr/bin/python3`); a recipe's own dependencies must already be installed for that python,
because the adapter installs nothing.

## 3. Let your user run commands as it, and nothing else

As root, write the rule to a file, check it, and only then put it in place:

```sh
echo '<operator> ALL=(outpost-train) NOPASSWD: ALL' > /root/outpost-train.sudoers
visudo -cf /root/outpost-train.sudoers
install -m 0440 /root/outpost-train.sudoers /etc/sudoers.d/outpost-train
```

This lets `<operator>` run any command as `outpost-train` without a password, and as no one else.
It is root-equivalent over that one user, which owns nothing of yours.

## 4. Name it in the installation file

```json
"trainers": [
  {"name": "this-laptop", "kind": "local", "accelerator": "none", "memory_gb": 16,
   "run_as": "outpost-train", "python": "/usr/bin/python3", "work": "/var/lib/outpost-train"}
]
```

`run_as` and `python` are required, `work` defaults to the folder above, and `run_as` is unique
across entries. An entry with no `run_as` is refused when the file is read.

## 5. Check it

Start `outpost-train serve`, then ask it to check the entry (`POST /check {"trainer":
"this-laptop"}`). It probes with `sudo -n` and a five-second timeout and answers `reachable` or
`unreachable` with the reason: the uid is not 0 and not yours, the python runs as that user, the
work folder is writable by both of you, and `/bin/kill` is allowed. A submit makes the same probes
before it spends the approval, and answers `409 trainer_unreachable` with the reason.

To prove it on this machine with a real user and real signals, run, by hand:

```sh
RUN_AS=outpost-train WORK=/var/lib/outpost-train PYTHON=/usr/bin/python3 make test-trainhost-user
```

It is in no CI list.

## 6. Undo it

As root:

```sh
rm /etc/sudoers.d/outpost-train
userdel outpost-train
rm -r /var/lib/outpost-train
```

Remove the entry's `run_as`, `python` and `work` keys and the entry itself, or the installation
file is refused.
