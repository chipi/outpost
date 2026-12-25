# B2 tier T1: the vision models on rendered cubes (2026-12-25)

The recorded run of tier T1 of [the Gemini-ER experiment](../../docs/wip/ARM-GEMINI-EXPERIMENT.md)
(section 5 has the results and the caveats): 200 frames of coloured cubes and boxes on a floor,
rendered in MuJoCo, and the answers of `robot-er2` and `robot-vlm` (Qwen3-VL) to the vision
segment's `point` and `detect`, called through the model gateway.

It is kept so that the table can be rebuilt offline from any checkout, and rescored with another
scorer or another parser without a call or a cost. Nothing in it is an evaluated run of the lab.

| File | What |
| --- | --- |
| `frames/f000.png` to `f199.png` | the 200 renders, 640x480, lossless |
| `truth.json` | per frame: camera, lights, seed, and per object the pose, the projected corners, the truth box, the visible centre and its visible fraction; two objects are marked skipped (under 50 % visible) |
| `calls.jsonl` | every call record the gateway wrote, 510 live calls (the request, the model's raw reply, the parsed answer, latency, tokens, `cost_usd`) |
| `cache.jsonl`, `cache.sha256` | the sealed cache: the records that gave an answer, and its identity |
| `results.json` | what `score` printed |
| `MANIFEST.json` | the sha256 and size of every file above, and the cache's identity |

## Rescore

```text
libs/mujoco/.venv/bin/python scripts/experiments/b2_vision.py score --out datasets/b2-vision-t1
```

`score` checks the manifest, loads the sealed cache and replays every request in replay mode. It
needs no key and makes no network call. Add `--write` to rewrite `results.json`. The records' replies
were read by the gateway's parser `openai-compat-2`; ten of them (the `parse_failure` calls) are
readable by `openai-compat-3`, which is a later, separate rescore.

## Provenance and licence

- Made by `scripts/experiments/b2_vision.py` of this repository, seed 20261225, on 2026-12-25;
  the sealed cache's identity is in `cache.sha256`.
- The frames, `truth.json` and the scoring files are the project's own synthetic data, under
  CC BY 4.0 ([`LICENSE-DATA.md`](../../LICENSE-DATA.md)).
- `calls.jsonl` and `cache.jsonl` hold the replies of two models, recorded as they were returned
  (Google's Gemini Robotics-ER 2 preview, Qwen3-VL through OpenRouter). The project claims nothing
  over them; the providers' terms for their outputs apply.
- No key, header or person is in it: the frames are synthetic and the gateway redacts the key from
  every record.

## Size

About 5 MB: the frames 1.6 MB, `truth.json` 0.7 MB, the two record files 1.3 MB each.
Re-running the experiment would add a folder of the same size; the next tier's data does not
belong here.
