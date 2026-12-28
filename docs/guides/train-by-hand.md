# Train somewhere else and bring the result home

**Read [How we train](how-we-train.md) first.** On a machine someone else runs, the lab cannot keep
its containment rule for you: start the recipe there as a user, a container or a virtual machine
that reaches nothing it does not need.

**Status: provisional.** Written on 2026-12-26 for [RFC-0057](../rfc/RFC-0057-where-training-runs-trainers-as-plug-ins.md)
steps 1 and 2, from the code and its tests (`libs/learning`). The commands run against a synthetic
result in the tests; nothing here has run against a real trainer, a real recipe or a real robot.
The trainer service, Mission Control's request ledger and the Observatory's training pages are built
([How we train](how-we-train.md) runs a job through them); this page is for a machine they do not
reach.

This is the manual path: the lab writes a job, you carry it to any machine you can train on (a
Colab, a friend's GPU, a rented box, the DGX by hand), and you carry the result back. The lab
checks what comes back and never trusts the trainer's word.

`outpost-learn` is the console script of `libs/learning` (`make sync-learning`, then `uv run outpost-learn`
from that folder); `outpost-runner` is the runner's.

## 1. Describe the place

Add a `manual` entry to the installation file (`~/.config/outpost/installation.json`):

```json
"trainers": [
  {"name": "friend-colab", "kind": "manual", "owner": "a-friend", "accelerator": "cuda",
   "memory_gb": 16, "max_runtime": "12h"}
],
"import_key_file": "~/.config/outpost/import.key"
```

`import_key_file` is a file only you can read (mode 0600, your own); put one line of text in it.
The key itself never goes in the installation file. Unknown keys and a secret-looking string in an
entry are refused. `ssh` entries parse, but nothing sends a job to them yet; a `local` entry runs
through the trainer service as another user ([the guide](train-as-another-user.md)).

## 2. Make the job

Write a spec: the shape of `job.json` (`libs/learning/src/learning/job.py`), with `input_files` for
files that travel with it. A commit is the full 40-digit sha, never a branch. A runtime is one
number and one unit (`210m`, not `3h30m`).

```sh
outpost-learn job make --spec spec.json --out jobs/first
```

It holds the job to the entry (memory, accelerator, the longest run, no cost cap on a manual entry)
and writes `jobs/first/` with `job.json`, the inputs and a manifest. It prints the job id, the
sha256 of `job.json`. A lock or image it cannot check offline is listed as `unchecked`. Add
`--start 2026-12-27T03:00:00Z` to check an entry's window.

## 3. Train, and build the result

Carry `jobs/first/` to the trainer. The recipe produces, in one folder:

- `<sha256>.onnx`, named by its own checksum, and `<sha256>.onnx.json` with `task`, `obs_layout`,
  `policy_step_s`, `lateral_limit`, `robot` and `layer`;
- `result.json` (the job id, the state, whether it was late, the trainer, the recipe, the lock's
  hash) and `curves.json`;
- `job.json`, copied from the job, so the lab can check the id;
- optionally a checkpoint `.pt`, listed in `result.json` by its hash. It is stored and never opened.

Back home:

```sh
outpost-learn result make results/first
```

It refuses what the import would refuse, then writes `manifest.json` and prints the bundle's hash.

## 4. Import

```sh
outpost-runner model import --bundle results/first --job <the job id>          # a check, writes nothing
outpost-runner model import --bundle results/first --job <the job id> --confirm
```

The first prints the receipt with `"written": false`. The second needs your key file. It writes
`training/<job id>/` first, then the model, its record and `<sha256>.onnx.train.json` into
`models/`, and prints the receipt. The receipt first says `"models_written": false` and says `true`
once the model is in `models/`. While it is being written, or if the import stops before that (a
full disk, a folder you cannot write), the Observatory shows the run as "model not stored" and
Mission Control refuses to confirm it; if it is not still running, run the same command again to
finish it. Run again after it finished, it prints the same
receipt. A result that arrived after its window is imported and labelled `late`.

Importing does not promote anything. The model's `trained_on` is empty, so the profile's drift
report cannot flag it yet; evaluate it with the lab's own checks before any promotion.

## What this does not cover

- Sending a job to a trainer, reading its state, or fetching: the trainer service (step 5).
- The Observatory's model page (its training-run pages are built).
- A detector job or result: refused as not built.
- Refusing an ONNX's external data or custom operators by reading the model: only a file named like
  external data is refused.
