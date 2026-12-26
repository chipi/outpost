# libs/trainhost: the trainer service

[RFC-0057](../../docs/rfc/RFC-0057-where-training-runs-trainers-as-plug-ins.md), step 5 and the
`local` adapter of step 6. A uv project (`outpost-train`, module `outpost_train`, console
script `outpost-train`) with `runfile`, `outpost-modelgate` and `outpost-learning` as path sources
and no third-party package. `scripts/check_boundaries.py` lets the unit import
`runfile`, `outpost_modelgate` and `learning` only (the operator's go, 2026-12-26), and no unit
imports it. A Mission Control test may not start it (`scripts/check_test_stacks.py`).
Tests: `make test-trainhost` (in `ci-fast`).

**Built:** `outpost-train serve`, the HTTP API below, the approval token's check, the `local`
adapter, restart recovery, `fetch`. **Not built:** the `ssh` adapter (step 6), the
Workshop's trainer view and the Observatory's Learning view (step 8), any GPU swap, any contact with
the DGX, Mission Control calling the service (the operator carries the token to it).

## serve

```sh
outpost-train serve [--bind 127.0.0.1:8090] [--installation FILE]
```

Loopback by default. Bound beyond it, the service refuses to start without `$OUTPOST_TRAIN_TOKEN`,
and every call but `GET /trainers` needs `Authorization: Bearer <token>` (a token that is
set is also required on loopback). That token is the service's own and is not the approval. The
installation names the `trainers`, the `approval_key_file` and where the jobs are kept:
`<state>/train` (`layout.state`). On SIGTERM the service stops and **leaves running trainings
running**.

State, one folder per job under `<state>/train/<job id>/`: `job.json`, `handle.json`, `status.json`
(state, history, each phase's pid, start time and deadline), `logs.txt`, `bundle/` (the job
bundle as copied in), `work/` (`src` the checkout, `inputs`, `home`), `result/` (what `fetch`
assembled); `nonces/<nonce>` (one file per spent approval) and `checks.json` beside them. A restart
re-reads it.

## Set-up and the example

`libs/trainhost/setup/make-user.sh` makes the user, the work folder (3770) and the sudoers rule,
safely and twice-runnable, with `--dry-run` and `--undo` (`sudo sh libs/trainhost/setup/make-user.sh`);
it is tested with stub commands on `PATH` and never by a real run. `libs/trainhost/example/` is a
recipe that works end to end from this repository: standard library only, a couple of seconds, a
valid small ONNX model with its sidecar, curves and checkpoints, a smoke gate, and a save on
SIGTERM; `make_spec.py` writes its spec from git. The guide is
`docs/guides/train-as-another-user.md`.

## The commands

`outpost-train` is also the client, for one real run from start to end (the guide is
`docs/guides/train-as-another-user.md`). Each reaches the service the installation's
`train_service` names (`--service URL` overrides), with `$OUTPOST_TRAIN_TOKEN` when it is set.

| Command | What it does |
| --- | --- |
| `make-key FILE` | a new random key (mode 0600, absolute path, never printed, never over an existing file), for `approval_key_file` |
| `check ENTRY` | `POST /check`; exit 0 when reachable |
| `submit JOB_DIR` | `POST /submit`; the approval is read from a hidden prompt, or one line of stdin when that is not a terminal, **never from an argument** |
| `watch JOB` | follows the state and the log to the end; exit 0 for `done` or `stopped_with_checkpoint`, 1 otherwise |
| `cancel JOB` | `POST /jobs/<id>/cancel`, the approval read as for `submit` |
| `fetch JOB` | `POST /jobs/<id>/fetch`, the approval read as for `submit`, then prints the bundle and **the exact `outpost-runner model import` command** (with `--installation` and the import key file's path; the key is never read) |
| `clean JOB [--force]` | removes a finished, fetched job's work folder: what the run-as user made is deleted as that user, the rest by you. A live job, or one whose result was never fetched, only with `--force`. It never touches `<state>/train/<job>` |

## API

JSON in and out; every answer is `{"ok": true, ...}` or `{"ok": false, "error": {"code", "message",
...}}`.

| Call | Answer |
| --- | --- |
| `GET /trainers` | `{trainers: [{name, kind, accelerator, memory_gb, owner, rate_usd_per_h, max_runtime, keep_clear, ends_before, last_check}]}`: capabilities are the owner's word; `last_check` is null before the first check |
| `POST /check {trainer}` | `{trainer, status, detail, at}`: `reachable` or `unreachable` for `local` (the sudo probes below: the run-as user's uid, its python, the work folder, `/bin/kill`), `not checked` for `manual` (hand-carried) and for `ssh` (not built) |
| `POST /submit {job_dir, approval}` | `202 {job_id, trainer, kind, state, ..., existing: false}`; `200` and the first handle, `existing: true`, for a job id that was submitted before |
| `GET /jobs/<id>` | `{job_id, trainer, kind, state, reason, history, phase, submitted_at, started_at, ended_at, late, smoke}` |
| `GET /jobs/<id>/logs?since=N` | `{text, since, next, size, state}`: from byte N, at most 256 KiB; **unredacted**: a recipe must not print its environment |
| `POST /jobs/<id>/cancel {approval}` | `202 {cancelled: true}` (SIGTERM, then SIGKILL, best effort); `200 {cancelled: false}` for a job that ended |
| `POST /jobs/<id>/fetch {approval}` | `200 {job_id, state, late, bundle, bundle_sha256, model_sha256}` |

A `manual` trainer refuses submit, cancel and fetch (`409 no_adapter`: its states are entered in
Mission Control); an `ssh` one answers `501 adapter_not_built`. Other refusals: `422 bad_bundle`,
`job_refused` (with `reason`: a `learning.job` code), `input_missing`, `bad_template`, `bad_entry`,
`bad_repo`, `image_not_supported`; `409 trainer_busy` (one live job at a time on a
local trainer), `not_terminal`, `no_result` (a `cancelled` or `expired` job), `no_model`,
`no_sidecar`, `no_curves`, `result_refused`; `404 no_such_job`, `no_such_trainer`; `401
unauthorized`.

## The HTTP edge

A `Host` header that is neither loopback nor the name the service is bound to (nor `train_service`'s
host) is `403 bad_host`; a POST that does not say `Content-Type: application/json` is
`415 unsupported_media_type`; a negative or non-numeric `Content-Length` is `400 bad_request` and an
over-large one `413`.

## The approval

`submit`, `cancel` and `fetch` need `approval`: a token `learning.approval` makes
(`libs/learning/CONTRACT.md`) with the installation's `approval_key_file`, bound to the job id,
trainer,
commit, `usd_cap`, `gpu_hours_cap`, `ends_before` and **the action**. Mission Control makes it when
the operator presses its button (`apps/mission-control/CONTRACT.md`). The service checks it
against the job **it holds** (never the job the caller describes), reads the key file on each call,
and keeps the nonces it accepted (a file made with `O_EXCL`, so a nonce is spent once even
by two requests at once). Every refusal is `403 approval_refused` with a `reason`: `missing`,
`malformed`, `bad_signature`, `expired`, `wrong_job`, `wrong_trainer`, `wrong_commit`,
`wrong_caps`, `wrong_window`, `wrong_action`, `reused`, `no_key`, `key_file`. A token for a submit
does not cancel or fetch. A submit of a job that exists spends no nonce (a retry whose answer
was lost gets its first handle). A nonce is spent only after the job's state allows the action (a
fetch of a job still running, or a cancel of one that ended, spends nothing). A local process with
no token cannot submit.

**The honest limit:** any process that can read `approval_key_file` can make a token, so the token
stops a process that cannot (a local script, an agent), not one that can.

## The local adapter

- **Who runs it.** The service stays yours and keeps the keys. The recipe and its git checkout run
  as the entry's `run_as` user through `/usr/bin/sudo -n -u <run_as> --` (always `-n`).
  `run_as` (required, unique across entries), `python` (required, absolute) and `work` (default
  `/var/lib/outpost-train`) are keys of a `local` entry; **an entry with no `run_as` is
  refused when the installation is read, so there is no configuration that runs a recipe as you.**
  Set-up, check and undo: `docs/guides/train-as-another-user.md`. The only other launcher,
  `DirectLauncher`, runs as the calling user for the tests and is an argument of `Service(...)`'s
  constructor and of nothing else: no installation key, option, variable or HTTP call
  reaches it (`tests/test_run_as.py` holds that).
- **Files.** `<state>/train/<job>/` stays yours (job, status, logs, exit codes, nonces, bundle,
  result). The recipe's work is `<work>/<job>/` (`src`, `home`, `inputs`), made by the
  service and writable by the user's group, with the sticky bit; `inputs` and what is in it are
  yours and read-only to the recipe. The exit code is written by your own `sh`, outside the
  sudo, so the recipe cannot forge it. The checkout is made with `GIT_TERMINAL_PROMPT=0` and
  `GIT_ALLOW_PROTOCOL=file:https` (that user has no ssh keys).
- **Before and while it runs.** The user's uid is read again through sudo before the checkout and
  before
  each spawn, and a uid that is 0 or the service's own fails the job before anything runs. The work
  folder
  must have mode **3770** (checked by the probe), the user's home must be the work folder (a user
  such as
  `nobody` or a person's login is refused), and the service holds an exclusive `flock` on the work
  folder
  while it runs, so a second service on the same folder refuses to start (two would kill each
  other's
  jobs). A request body that stalls is cut off after a socket timeout.
- **A kill that does not take.** The user-wide KILL is sent again, up to four times, until `kill -0
  -- -1`
  as the user says it has no process. If it still has one, a spawn does not start, a phase's end is
  recorded `failed` (never a clean end) and a fetch is `409 stop_failed`. A fetch makes the
  user-wide kill
  only when no other job of that trainer is live (the phases of a job that ended already ended with
  one):
  it would end the other job.
- **Fail closed.** `POST /check` and every `submit` (before it spends the approval) probe with `sudo
  -n` and a 5 s timeout: the uid is not 0 and not the service's own, the python runs,
  the work folder is writable by both and mode 3770, the user's home is the work folder, `/bin/kill`
  is allowed. A failed probe is `unreachable` or
  `409 trainer_unreachable` with the reason.
- **The checkout.** `git clone` of `recipe.repo`, `git checkout --detach <commit>`, HEAD read back
  to the full commit. `environment.lock_sha256` must equal the sha256 of the
  nearest `uv.lock` at or above the entry's folder in the checkout (a recipe in a folder of a larger
  repository names its own lock, not the repository's), else the job is `failed` before anything
  runs. An `image_digest` is refused at submit. **The adapter installs nothing and makes no
  venv:** the recipe runs with the entry's `python`, so a recipe's own dependencies must already
  be there.
- **The recipe.** `recipe.entry` (and `smoke_entry`) is **a Python script inside the checkout**
  (relative, no `..`), run as `python <entry> <arguments>` with the checkout as its working
  folder. The arguments: for each `args.template` field the job has (`checkpoint_interval`, `seed`,
  `max_runtime`, `out_dir`, `attempt`, `resume_from`) the flag and then the value as
  two words, then `args.extra`. A template naming another field is refused `bad_template`.
  **`resume_from` is passed as a value only**; no checkpoint is fetched or placed for it.
  Inputs (`inputs/<name>` of the job bundle, each held to its hash) land in
  `<work>/<job>/inputs/<name>`, `../inputs/<name>` from the recipe's folder; an input the bundle
  does not carry
  is `input_missing`.
- **The environment is clean:** `PATH`, and a `HOME` that is the job's own folder
  (`<work>/<job>/home`), through `env -i`. The service's own environment never reaches the recipe.
- **The window** (`learning.window_ok`) is checked at submit with the service's clock: a start
  inside the entry's `keep_clear`, or one that cannot end before `ends_before`, makes the
  job `expired` and runs nothing. The smoke's time counts. `late` is true when the job ended, plus
  the entry's teardown, after its own or its entry's `ends_before`.
- **The smoke gate.** When the job's gates include `smoke`, `recipe.smoke_entry` runs first, bounded
  by `smoke_runtime`. Only its exit code and `<out_dir>/smoke.json` are read, never a
  log: it passes on exit 0 with a `smoke.json` that is a JSON object (and, if it has a `commit`, the
  job's). Otherwise the job is `failed` and **the training is never started**. The
  job's `smoke.passed` is true only for a clean exit with a passing `smoke.json`. Both are the
  recipe's own word.
- **Stopping.** `kill -TERM -- -1` as the run-as user, then, after the grace period, `kill -KILL --
  -1` as that user (which also takes a `setsid` child), then your own shell last.
  That user hosts one job at a time, so the recipe's process group does not matter, and a recipe
  that saves a checkpoint on SIGTERM gets its chance in whatever group sudo put it.
  Both signals come from one builder (`launcher.kill_all_argv`) with one guard: it is built only
  from a uid the probe read that is neither the service's own nor 0, because `kill -1` as
  your own user would end your session. The KILL is also made at the end of every phase, before
  every spawn and before a fetch reads anything. A pid that is no longer the process
  that was started is never signalled. A timed run with a `.pt` in `out_dir` is
  `stopped_with_checkpoint` (not a failure), else `failed`; a cancel before the first save is
  `cancelled`.
- **`logs.txt`** is capped (64 MiB): past it the file is cut back to half and a `log cut` line says
  so.
- **Restart.** Each phase's process is found again by its pid and start time (`/proc`, else `ps`).
  One that is alive is watched to its end; one that ended while the service was down is
  read from its exit code; one that cannot be found is `interrupted`.
- **`fetch`** reads only `<work>/<job>/src/<out_dir>`, after the user-wide kill, through
  descriptors: the walk from the work folder opens each folder with `O_DIRECTORY | O_NOFOLLOW`, and
  a file needs `S_ISREG` on its descriptor (opened `O_NOFOLLOW | O_NONBLOCK`, so a FIFO cannot hang
  the service) and the same descriptor, size and name after it was read. A link, a FIFO, a
  file that is not readable or one that changed is a coded `409` (`unsafe_path`, `not_regular`,
  `unreadable`, `changed`). It takes the highest `model_<N>.onnx`, renamed to
  `<sha256>.onnx`, with its `model_<N>.onnx.json` and `curves.json`, the newest `*.pt` named by its
  hash (never opened), `job.json` and a `result.json` (state, `late`, the trainer entry,
  the recipe as submitted, the lock, `reported_hardware` from this host, `checkpoint_sha256`), held
  to `learning.result.check_result` before it is put in `<job>/result/`. **The service
  never writes `models/` and never imports:** you run `outpost-runner model import --bundle DIR
  --confirm` with your key.

**What stays open (2026-12-26).** The recipe is another user, not a sandbox: it can reach the
network, loopback services included, read any world-readable file (`/tmp`, `<work>` of
other jobs if their mode allows) and use the CPU and the disk. The sudoers rule is a root-equivalent
right over `run_as` and nothing else. macOS is not verified. The CI tests use a fake
sudo and prove the wiring (the argv, the probes' parsing, the order of the kills, the guard) and the
fetch hardening; a real second user and real signals are proved only by
`make test-trainhost-user`, by hand, which includes a recipe that saves a file on SIGTERM.

## Not covered

- Nothing runs on a GPU here and nothing reaches a network: the tests use a fake recipe in a scratch
  git repository on loopback.
- A recipe's own dependencies, a venv, `uv sync` and an image are not handled (see above).
- Not a sandbox (see "What stays open"); logs are unredacted; the token can be made by any reader of
  the key file.
- One job at a time per local trainer; no queue.
- Only Linux was run; process identity falls back to `ps` elsewhere, untested.
