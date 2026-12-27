# libs/learning: training jobs and results

[RFC-0057](../../docs/rfc/RFC-0057-where-training-runs-trainers-as-plug-ins.md), steps 1 and 2. A
uv project (`outpost-learning`, module `learning`) with runfile and `outpost-modelgate` as path
sources and no third-party package. `scripts/check_boundaries.py` lets it import `runfile` and
`outpost_modelgate` only (the operator's go, 2026-12-26); the runner and Mission Control (step 4: the
request ledger holds a job to `learning.job`) may import it.

**Built:** the result bundle, its checks, and the import (step 1); the job, its window and the
manual path (`outpost-learn`, the `trainers` keys; step 2); the approval token (`approval.py`, step
5, below). The trainer service and
the `local` adapter are `libs/trainhost` (step 5). **Not built:** the `ssh` adapter (step 6).
Mission Control's ledger and the Observatory's pages are built
(steps 3 and 4).

## The bundle

A folder holding `manifest.json` and the files:

```json
{"bundle": 1, "kind": "result", "files": {"<relative path>": "<sha256>"}}
```

- Its identity is `sha256(canonical_json(manifest))` (`outpost_modelgate.canon`, the form RFC-0056
  uses); `manifest.json` is not in `files`. `kind` is `result` (what a trainer brings back) or
  `job` (what the lab sends). It is not RFC-0052's sealed-cache bundle, whose layout is not fixed
  (RFC-0052 section 4).
- Refused: an absolute path, `..`, a backslash, a symlink anywhere, a file the manifest does not
  list, a listed file that is missing or whose hash differs, a file over `max_bytes` (default 2
  GiB) or a total over `max_total` (default 8 GiB), a suffix off the allow-list (`.onnx .json .txt
  .log .rvc2 .tar .pt`), and a name ending `.data` or `_data` (the one built refusal of ONNX
  external data).
- A `.pt` is a pickle. It is hashed like any file and never opened: no code here or in the runner
  reads one.
- A `.tar` goes through `safe_extract` (regular files and folders only, relative paths, no `..`, no
  link, no device, within the caps, all checked before the first byte is written). The import
  extracts each `.tar` into a scratch folder to prove it and stores it as it came.

## A policy result

| File | Holds |
| --- | --- |
| `<sha256>.onnx` | the model, named by its own sha256 |
| `<sha256>.onnx.json` | `task`, `obs_layout`, `policy_step_s`, `lateral_limit`, `robot`, `layer` |
| `result.json` | `{"result": 1, "job_id", "state", "late", "trainer": {"name", "kind", "owner"?}, "recipe", "lock_sha256", "kind"?: "policy", "reported_hardware"?, "checkpoint_sha256"?, "trainer_metrics"?}` |
| `curves.json` | an object of curves by name, each a list of `[step, value]` pairs: `{"loss": [[1, 0.9], [2, 0.7]]}` (the lab reads no tfevents). Import does not check the pairs; the Observatory names a curve of another shape as not drawn |
| `job.json` | optional, the job as sent: its canonical sha256 must be `job_id` |
| `<name>.pt` | optional, named by `checkpoint_sha256`; stored, never opened |

`result.json`, `curves.json` and the sidecar are read as JSON, so a `NaN` or `Infinity` in
one is refused `bad_json` at import (JSON has neither), as is a nesting too deep to parse;
they never land where a reader would serve them.

`state` is one of `done`, `stopped_with_checkpoint`, `interrupted`, `failed` (`learning.states`). A
timed run that stopped with a checkpoint is not a failure. `trainer_metrics` and
`reported_hardware` are the trainer's words, kept and shown as such. A `kind: "detector"` result is
refused `not_built`.

## The import

```python
import_result(bundle_dir, inst, *, confirm=False, key=None, caller="cli", job_id=None, robot=None, layer=None,
              write_model=None, now=None) -> Receipt
```

- **Without `confirm` it is a check:** everything is verified, nothing is written, the receipt says
  `written: false`.
- **With `confirm`,** `key` must equal the content of the installation's `import_key_file` (a
  mode-0600 file the operator owns, read with `outpost_modelgate.keyfile.read_key_file`, compared
  with `hmac.compare_digest`). No key file named: refused `no_import_key`. There is no
  unauthenticated mode. The honest limit: the CLI's `--key-file` defaults to the installation's own
  key file, so any process running as the operator's user can read it and import. The key guards
  against an accident and against other users of the machine, not against a process running as the
  operator; the RFC accepts it ("your word in the acting session"). The default stays.
- **`write_model` is `outpost_runner.model.import_model`.** The runner's code writes the record;
  this library may not import the runner. `trained_on` stays empty and `runfile.modelrecord` is
  unchanged (RFC-0057 section 2's known rule-1 gap).
- **Write order:** (1) verify everything; (2) `training/<job id>/` gets the bundle verbatim and
  `receipt.json` (staged, then renamed), with `models_written: false`; (3) `models/` gets
  `<sha>.onnx`, `<sha>.onnx.json` and `<sha>.onnx.train.json`, then `receipt.json` is rewritten
  (a temporary file in the same folder, then renamed) with `models_written: true`. A failure at
  step 3 leaves training written, `models_written: false` and no model file in `models/`; running
  the same import again finishes it and gives the true receipt. The Observatory shows a run whose
  receipt says false as "model not stored", and Mission Control's `confirm-import` refuses it `409
  model_not_stored`. A receipt from before the field has none: it is not read as unwritten (the
  Observatory says `model_stored: null`, "does not say"; Mission Control accepts it as it did), and
  a rerun that finds the three files in place adds `models_written: true`.
- **Staging is on the data folder's filesystem.** The copy of the bundle, the `.tar` proof, the
  model writer's scratch and the backup of what the import touches are in one `.import-XXXX` folder
  under `<data>/training` (a bundle may be 8 GiB, and the system temp folder may be memory). Its
  name is not a job id, so the Observatory's list skips it. It is removed on success and on every
  failure that raises, and a check (no `--confirm`) removes it and any folder it had to make, so a
  check leaves nothing. A crash (a kill, a power loss) leaves that one folder, and a `.<job id>.XXXX`
  one if it came during the training write: nothing reads them and they are safe to delete. A check
  needs `<data>/training` to be writable for the time it runs, and an installation that names no
  data folder stages in the system temp folder before it is refused `not_named`.
- **What is read is a copy.** After the first check each listed file is copied (opened without
  following a link, hashed as it is copied) into a private scratch folder, the copy is verified
  again, and every later check, the receipt and the writes use the copy: a file swapped after the
  check is refused, never stored.
- **A model's record is never replaced.** `models/<sha>.onnx.json` that exists and differs from
  what the writer would write is refused `record_exists`; only all three files present and
  identical is a no-op, and a failure restores every file the import touched.
- **Idempotent:** the same bundle again returns the stored receipt and rewrites nothing. Another
  bundle for the same job id is refused `job_exists`; other bytes under the model's name,
  `model_exists`.
- **The receipt:** `{"receipt": 1, "bundle_sha256", "job_id", "model_sha256", "robot", "layer",
  "late", "written", "models_written", "imported_at", "caller", "training_dir", "models": [...]}`.
- **`<sha>.onnx.train.json`** (a separate file, because `modelrecord.check` refuses unknown keys):
  `train`, `job_id`, `bundle_sha256`, `model_sha256`, the trainer (name, kind, owner), the recipe,
  `lock_sha256`, `state`, `late`, `imported_at`, `caller`, and `trainer_words` (the trainer's
  metrics and reported hardware).

### The CLI

```sh
outpost-runner model import --bundle DIR [--check-only | --confirm] [--job ID] [--robot R] [--layer L] [--key-file F] [--installation FILE]
```

Prints the receipt as JSON. Without `--confirm` it is a check. `--confirm` with no
`import_key_file` in the installation exits non-zero. `--key-file` names the file holding the key
presented (default: the installation's own). The single-file form, `outpost-runner model import
<SHA256>.onnx [--key-file F]`, is key-gated the same way (the same `read_key` and `authorize`) and
writes `<sha>.onnx.receipt.json` beside the record in `models/` (no `training/` folder, so the
Observatory's Training list is unaffected); it never replaces a record that differs.

Installation key (`runfile.installation`): `import_key_file` (absolute, `~` allowed). The
folder of imported results is always `<data>/training` (`runfile.layout.training`); no
installation key moves it, so the importer and the Observatory read one place.

### Refusals

`unauthorized`, `no_import_key`, `key_file`, `no_manifest`, `bad_manifest`, `wrong_kind`,
`bad_path`, `symlink`, `bad_member`, `bad_tar`, `not_in_manifest`, `missing_file`, `hash_mismatch`,
`too_large`, `suffix_not_allowed`, `external_data`, `bad_json`, `missing_key`, `unknown_key`,
`bad_state`, `bad_value`, `bad_version`, `bad_kind`, `not_built`, `wrong_job`, `wrong_robot`,
`wrong_layer`, `wrong_model`, `onnx_not_named_by_hash`, `bad_model`, `unlisted_checkpoint`,
`job_exists`, `model_exists`, `record_exists`, `bad_job`, `not_named`, `training_write_failed`,
`models_write_failed`, `model_refused`. Each is a `learning.errors.Refused` with that `code`; the
tests name them.

## A job (step 2)

`job.json` is canonical JSON and `job_id = sha256(canonical_json(job.json))`, so the trainer's name
and `attempt` are in the id: the same content on two trainers is two jobs, a retry is a new one.

```json
{"job": 1, "kind": "policy", "trainer": "<entry>",
 "recipe": {"repo": "...", "commit": "<40 hex>", "entry": "...", "smoke_entry": "...",
            "environment": {"image_digest": "sha256:<hex>"}, "args": {"template": {}, "extra": []}},
 "checkpoint_interval": 50, "seed": 7, "max_runtime": "210m", "smoke_runtime": "6m", "out_dir": "logs/out",
 "attempt": 1, "resume_from": "<sha256>",
 "requirements": {"accelerator": "cuda", "memory_gb": 8, "ends_before": "2026-12-27T23:20:00Z",
                  "usd_cap": 5, "gpu_hours_cap": 3},
 "inputs": {"<name>": "<sha256>"}, "profile": {"sha256": "...", "values": {}}, "gates": ["smoke"]}
```

An environment is `{"image_digest": ...}` or `{"lock_sha256": ...}`, one only. `kind`, `inputs`,
`gates` and `recipe.args` are filled in when left out, so the id is of the job as `Job.to_doc()`
writes it. Durations match `^[1-9][0-9]*[smhd]$`. A string that looks like a credential anywhere in
a job is refused (`secret_in_job`). A `detector` job is `not_built`.

- **`validate(job, trainers) -> Report`:** `refusals` (each a `JobRefused`: `unknown_trainer`,
  `memory_over`, `accelerator_missing`, `usd_cap_on_manual`, `runtime_over`) and `unchecked`. A
  lock or an image the lab cannot check offline is `unchecked`, not refused.
- **`window_ok(job, entry, start) -> (ok, why)`:** the start is outside every `keep_clear` span
  (`HH:MM-HH:MM` UTC, may cross midnight, its end outside it) and `start + smoke + max_runtime +
  setup_min + teardown_min` is no later than the entry's `ends_before` (`HH:MM` UTC, of the start's
  own day) and the job's own `requirements.ends_before`. The smoke counts only with the smoke gate.
  A start with no timezone is refused. The numbers are entry data.
- **`write_bundle(job, inputs, dest)`:** a bundle of kind `job`: `job.json` and `inputs/<name>`,
  each file held to the hash the job names. An input with no file travels by reference. Written
  beside `dest` and renamed.

## The trainers keys (`runfile.installation`)

`trainers` is a list, parsed as `environments` are, into frozen `Trainer` entries
(`Installation.trainers`, `Installation.trainer(name)`); `train_service` is a URL with a port,
parsed and unused until step 5.

| Key | Rule |
| --- | --- |
| `name` | `^[a-z0-9][a-z0-9-]*$`, unique |
| `kind` | `local`, `ssh` or `manual` |
| `accelerator`, `memory_gb` | `none` or `cuda`; a positive number: the owner's word |
| `owner`, `rate_usd_per_h`, `max_runtime` | optional text; a number of 0 or more; one number and one unit |
| `host`, `user`, `key_file`, `known_hosts` | `ssh` entries only, all four required; the two files by absolute path |
| `run_as`, `python`, `work` | `local` entries only. `run_as` (required, a login name, never `root`, unique across entries) is the user the recipe runs as; `python` (required, absolute); `work` (default `/var/lib/outpost-train`, absolute). A local entry with no `run_as` is refused: there is no entry that runs a recipe as the operator |
| `keep_clear`, `ends_before`, `setup_min`, `teardown_min` | optional, any kind: spans, a time of day, whole minutes |

Unknown keys are refused, and so is a string that looks like a secret (an `sk-` key, a private-key
header, a GitHub, Hugging Face, AWS, Slack or Google token) anywhere in an entry.

## outpost-learn

```sh
outpost-learn job make --spec F --out DIR [--installation FILE] [--start 2026-12-27T03:00:00Z]
outpost-learn job show DIR
outpost-learn result make DIR
```

`job make` takes `job.json`'s shape with `input_files` {name: path}, holds the job to the
installation's entry (and, with `--start`, to its window), writes the bundle and prints `{"job_id",
"bundle_sha256", "dir", "unchecked", "window"}`. `job show` verifies a job bundle. `result make`
holds a result folder to what the import requires and only then writes `manifest.json`; it prints
the bundle's hash. The manual flow, `docs/guides/train-by-hand.md`: `job make`, carry it, train,
`result make`, `outpost-runner model import --bundle DIR --confirm`.

Job refusals: `missing_key`, `unknown_key`, `bad_value`, `bad_version`, `bad_duration`,
`bad_commit`, `secret_in_job`, `not_built`, `hash_mismatch` and the five `validate` codes above,
plus `window`.

## The approval token (step 5)

`approval.mint(key, *, job_id, trainer, commit, action, usd_cap, gpu_hours_cap, ends_before,
ttl_s=900, now=None, nonce=None) -> (token, claims)`, `approval.verify(key, token, *, job_id,
trainer,
commit, action, usd_cap, gpu_hours_cap, ends_before, now=None) -> claims` and
`approval.load_key(path)` (the gateway library's `read_key_file` of the installation's
`approval_key_file`, a new
absolute-path key). A token is `ap1.<base64url canonical JSON of the claims>.<hex HMAC-SHA256 of
that JSON>`; the claims are `{job_id, trainer, commit, usd_cap, gpu_hours_cap,
ends_before, action, nonce, expires_at}` (absent caps and window are null; `action` is `submit`,
`cancel` or `fetch`; the nonce is 32 hex digits; the expiry is epoch seconds, at most an hour
after the mint). `ApprovalRefused` codes: `malformed`, `bad_signature`, `expired`, `wrong_job`,
`wrong_trainer`, `wrong_commit`, `wrong_caps`, `wrong_window`, `wrong_action`, `bad_value`,
`no_key`, `key_file`. The nonce is the caller's to spend (the trainer service keeps them). The
honest limit: any process that can read the key file can make a token.

## Not built, and not checked

- ONNX external data and custom operators by reading the model: only the file-name refusal above
  exists.
- `robot` and `layer` of the job: the frozen `job.json` names neither, so the import holds the
  model to them only when the caller gives them (`robot=`, `layer=`; `--robot`, `--layer`). Without
  them the receipt's robot and layer are the model's own declaration, unchecked.
- `obs_layout` is required in the sidecar, but `import_model` writes
  `runfile.modelrecord.OBS_LAYOUT` into every record whatever the sidecar says: a model with
  another layout is recorded as `nav-1343-v1`.
- A detector job or result.
- A smoke gate that is required before a long or paid job (RFC-0057 section 2): `gates` is recorded
  and its time counted, but nothing refuses a long job that has none.
- A job's `profile` is carried and hashed; nothing yet reads it into the model record's
  `trained_on`.
