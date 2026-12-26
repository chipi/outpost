# libs/learning: training jobs and results

[RFC-0057](../../docs/rfc/RFC-0057-where-training-runs-trainers-as-plug-ins.md), steps 1 and 2. A
uv project (`outpost-learning`, module `learning`) with runfile and `outpost-modelgate` as path
sources and no third-party package. `scripts/check_boundaries.py` lets it import `runfile` and
`outpost_modelgate` only (the operator's go, 2026-12-26); the runner (and, from step 4, Mission
Control) may import it.

**Built:** the result bundle, its checks, and the import (step 1). **Not built:** the trainer
service, every adapter, Mission Control's request form and ledger, the Observatory's pages (steps 3
to 6).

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
| `curves.json` | the curves as JSON (the lab reads no tfevents) |
| `job.json` | optional, the job as sent: its canonical sha256 must be `job_id` |
| `<name>.pt` | optional, named by `checkpoint_sha256`; stored, never opened |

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
  unauthenticated mode. The honest limit: a process running as the operator's user can read the
  file; the RFC accepts it ("your word in the acting session").
- **`write_model` is `outpost_runner.model.import_model`.** The runner's code writes the record;
  this library may not import the runner. `trained_on` stays empty and `runfile.modelrecord` is
  unchanged (RFC-0057 section 2's known rule-1 gap).
- **Write order:** (1) verify everything; (2) `training/<job id>/` gets the bundle verbatim and
  `receipt.json` (staged, then renamed); (3) `models/` gets `<sha>.onnx`, `<sha>.onnx.json` and
  `<sha>.onnx.train.json`. A failure at step 3 leaves training written and no model file in
  `models/`; running the same import again finishes it.
- **Idempotent:** the same bundle again returns the stored receipt and rewrites nothing. Another
  bundle for the same job id is refused `job_exists`; other bytes under the model's name,
  `model_exists`.
- **The receipt:** `{"receipt": 1, "bundle_sha256", "job_id", "model_sha256", "robot", "layer",
  "late", "written", "imported_at", "caller", "training_dir", "models": [...]}`.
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
presented (default: the installation's own). The old form, `outpost-runner model import
<SHA256>.onnx`, is unchanged.

Installation keys (`runfile.installation`): `import_key_file` (absolute, `~` allowed) and
`training` (the folder of imported results, default `<data>/training`, `runfile.layout.training`).

### Refusals

`unauthorized`, `no_import_key`, `key_file`, `no_manifest`, `bad_manifest`, `wrong_kind`,
`bad_path`, `symlink`, `bad_member`, `bad_tar`, `not_in_manifest`, `missing_file`, `hash_mismatch`,
`too_large`, `suffix_not_allowed`, `external_data`, `bad_json`, `missing_key`, `unknown_key`,
`bad_state`, `bad_value`, `bad_version`, `bad_kind`, `not_built`, `wrong_job`, `wrong_robot`,
`wrong_layer`, `wrong_model`, `onnx_not_named_by_hash`, `bad_model`, `unlisted_checkpoint`,
`job_exists`, `model_exists`, `not_named`, `training_write_failed`, `models_write_failed`,
`model_refused`. Each is a `learning.errors.Refused` with that `code`; the tests name them.

## Not built, and not checked

- ONNX external data and custom operators by reading the model: only the file-name refusal above
  exists.
- `robot` and `layer` of the job: the frozen `job.json` names neither, so the import holds the
  model to them only when the caller gives them (`robot=`, `layer=`; `--robot`, `--layer`). Without
  them the receipt's robot and layer are the model's own declaration, unchecked.
- `obs_layout` is required in the sidecar, but `import_model` writes
  `runfile.modelrecord.OBS_LAYOUT` into every record whatever the sidecar says: a model with
  another layout is recorded as `nav-1343-v1`.
- A detector result, and anything about the trainer service.
