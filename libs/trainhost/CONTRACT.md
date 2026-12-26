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
`<state>/train` (`layout.state`). `$OUTPOST_TRAIN_PYTHON` names the python a local recipe runs with
(default: the service's own). On SIGTERM the service stops and **leaves running trainings
running**.

State, one folder per job under `<state>/train/<job id>/`: `job.json`, `handle.json`, `status.json`
(state, history, each phase's pid, start time and deadline), `logs.txt`, `bundle/` (the job
bundle as copied in), `work/` (`src` the checkout, `inputs`, `home`), `result/` (what `fetch`
assembled); `nonces/<nonce>` (one file per spent approval) and `checks.json` beside them. A restart
re-reads it.

## API

JSON in and out; every answer is `{"ok": true, ...}` or `{"ok": false, "error": {"code", "message",
...}}`.

| Call | Answer |
| --- | --- |
| `GET /trainers` | `{trainers: [{name, kind, accelerator, memory_gb, owner, rate_usd_per_h, max_runtime, keep_clear, ends_before, last_check}]}`: capabilities are the owner's word; `last_check` is null before the first check |
| `POST /check {trainer}` | `{trainer, status, detail, at}`: `reachable` or `unreachable` for `local` (its work folder is writable and its python exists), `not checked` for `manual` (hand-carried) and for `ssh` (not built) |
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
was lost gets its first handle). A local process with no token cannot submit.

**The honest limit:** any process that can read `approval_key_file` can make a token, so the token
stops a process that cannot (a local script, an agent), not one that can.

## The local adapter

- **The checkout.** `git clone` of `recipe.repo`, `git checkout --detach <commit>`, HEAD read back
  to the full commit. `environment.lock_sha256` must equal the sha256 of the checkout's
  `uv.lock`, else the job is `failed` before anything runs. An `image_digest` is refused at submit.
  **The adapter installs nothing and makes no venv:** the recipe runs with the service's
  python, so a recipe's own dependencies must already be there.
- **The recipe.** `recipe.entry` (and `smoke_entry`) is **a Python script inside the checkout**
  (relative, no `..`), run as `python <entry> <arguments>` with the checkout as its working
  folder. The arguments: for each `args.template` field the job has (`checkpoint_interval`, `seed`,
  `max_runtime`, `out_dir`, `attempt`, `resume_from`) the flag and then the value as two
  words, then `args.extra`. A template naming another field is refused `bad_template`.
  **`resume_from` is passed as a value only**; no checkpoint is fetched or placed for it. Inputs
  (`inputs/<name>` of the job bundle, each held to its hash) land in `work/inputs/<name>`,
  `../inputs/<name>` from the recipe's folder; an input the bundle does not carry is
  `input_missing`.
- **The environment is clean:** `PATH`, and a `HOME` that is the job's own empty folder
  (`work/home`), through `env -i`. The service's own environment (its tokens, any secret in it)
  never
  reaches the recipe, and the operator's real home, which holds the import key, the approval key and
  the ssh keys, is not its HOME. **This is not a sandbox:** the recipe still runs as the
  operator's user and can read any absolute path that user can, including those key files. The
  commit and the lock are what the operator trusts.
- **The window** (`learning.window_ok`) is checked at submit with the service's clock: a start
  inside the entry's `keep_clear`, or one that cannot end before `ends_before`, makes the job
  `expired` and runs nothing. The smoke's time counts. `late` is true when the job ended, plus the
  entry's teardown, after its own or its entry's `ends_before`.
- **The smoke gate.** When the job's gates include `smoke`, `recipe.smoke_entry` runs first, bounded
  by `smoke_runtime`. Only its exit code and `<out_dir>/smoke.json` are read, never a log:
  it passes on exit 0 with a `smoke.json` that is a JSON object (and, if it has a `commit`, the
  job's). Otherwise the job is `failed` and **the training is never started**.
- **`max_runtime`.** SIGTERM to the process group at the deadline, SIGKILL after a grace period. A
  `.pt` in `out_dir` makes it `stopped_with_checkpoint` (a timed run is not a failure), else
  `failed`. A cancel before the first save is `cancelled`; with a checkpoint,
  `stopped_with_checkpoint`. A recipe that exits non-zero is `failed`.
- **Restart.** Each phase's process is found again by its pid and start time (`/proc`, else `ps`).
  One that is alive is watched to its end; one that ended while the service was down is read from
  its exit code (the process runs under `sh`, which writes it to `<phase>.exit`); one that cannot be
  found is `interrupted`.
- **`fetch`** reads only `out_dir` (no link followed): the highest `model_<N>.onnx` renamed to
  `<sha256>.onnx` with its `model_<N>.onnx.json` and `curves.json`, the newest `*.pt` named by its
  hash (never opened), `job.json` and a `result.json` (state, `late`, the trainer entry, the recipe
  as submitted, the lock, `reported_hardware` from this host, `checkpoint_sha256`). It is held to
  `learning.result.check_result` before it is put in `<job>/result/`. **The service never writes
  `models/` and never imports:** the operator runs `outpost-runner model import --bundle DIR
  --confirm` with their key.

## Not covered

- Nothing runs on a GPU here and nothing reaches a network: the tests use a fake recipe in a scratch
  git repository on loopback.
- A recipe's own dependencies, a venv, `uv sync` and an image are not handled (see above).
- No sandbox; logs are unredacted; the token can be made by any reader of the key file.
- One job at a time per local trainer; no queue.
- Only Linux was run; process identity falls back to `ps` elsewhere, untested.
