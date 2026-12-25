# Draft: an amendment of ADR-0028 for remote models

**Status:** Draft, Proposed, 2026-12-25. Not accepted, and not yet in
[ADR-0028](../adr/ADR-0028-the-learning-lifecycle.md). This repository records an amendment as a
dated note at the top of the ADR or under the part it changes (`docs/adr/README.md`; ADR-0022's
amendment of 2026-12-17 is a section of the ADR). When the operator accepts this draft, its text
goes into ADR-0028 as "Amended 2026-12-NN" under decisions 2 and 6, and this page is deleted.

**Authors:** the computer vision session (the gateway side) and the robotics lab session (the
runner side). Each writes its own part; neither writes the other's.

**For:** [ADR-0044](../adr/ADR-0044-one-model-gateway-segmented-by-capability.md) and
[RFC-0052](../rfc/RFC-0052-the-model-gateway.md), which name this amendment and do not write it.
One amendment serves the arm plan's Track B and the navigator v2 plan's Track C.

## Why

ADR-0028 was written for a learned local controller: files on disk, a checksum, a promotion by the
operator. A remote model (a cloud model reached through the model gateway) has no files. Its
answer changes with the provider, and it is called over a network, from a process that holds a key.
Decisions 2 and 6 need a sentence for it.

## The gateway side (the computer vision session)

**To decision 2 (a model is its files and checksums).** For a remote model the artefact is the
whole **sealed cache**: the recorded calls, the prompt template and the parser version, as one
bundle named by its SHA-256. `remote@<sha8>` is the bundle's first eight hash characters, and the
profile's `models` block holds the full hash. Loading refuses a mismatch. A live call is recorded
and shown and is never named as a model.

**The profile changes in four places** (`libs/runfile/src/runfile/profile.py`, read 2026-12-25):

1. the `PLUGIN` pattern (`name@version` only), so `remote@<sha8>` fails it today;
2. the `learned@` exemption, which is for `local_controller` alone;
3. `_check_models`, which ties a name to its hash for `learned@` only;
4. the real-variant refusal, which names `LEARNED`.

A `perception` interface in `INTERFACES` carries the name.

**Decision 4 stands.** A remote model never has the last word: a point or a proposal passes the
arm side's checks first.

## The runner side (the robotics lab session)

**Runner side: the robotics lab session writes this.** The points below are an outline from
[the gateway's draft pages](ARM-MODELGATE.md), for the author to confirm, change or replace. None
of it is decided.

- **Replay-only evaluation for frozen-frame sets.** Only a replay of a sealed cache is evaluated
  or promoted. Replay covers only unchanged navigator behaviour: a question the cache does not
  hold is `no_answer: cache_miss`. How `outpost-runner` imports a bundle (`model import` takes an
  `.onnx` and a sidecar today), and how an evaluation names it, is the runner's to write.
- **Closed-loop runs are recorded live and never promoted**, until a lockstep simulator exists
  (the navigator v2 plan's B3). A cache keyed on an image hash misses in a real-time simulator.
- **The sealed-cache identity in the runner:** where `remote@<sha8>` appears in a run's build
  identity (`libs/runfile/src/runfile/build.py` names `ctrl@` and `walker@` only today).
- **Decision 6's consequence for the simulator rehearsal.** ADR-0028 decision 6 refuses a remote
  model on a real robot, so a goal that needs one cannot pass the simulator rehearsal that
  ADR-0027 decision 5 asks of a real run. Whether that reading is right, and how `sim_first` (the
  rehearsal) treats a goal with a remote model, is the runner's to settle.

## Not decided here

The wording that goes into ADR-0028; the operator's acceptance; whether the amendment waits for
the first replay evaluation to exist.
