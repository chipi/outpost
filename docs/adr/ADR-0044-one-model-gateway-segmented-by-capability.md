# ADR-0044 — One model gateway, segmented by capability

**Status:** Accepted by the operator, 2026-12-25 (in the computer vision session's chat), with
RFC-0052, RFC-0053 and the ADR-0028 amendment. Amends [ADR-0042](ADR-0042-one-sensor-viewer.md)
(decisions 4 and 8, as proposed in RFC-0052 section 9). **Date:** 2026-12-25
**Not built:** nothing. `libs/modelgate` does not exist; every decision below is accepted and none
is built. The arm plan's steps B1 to B5 (the library, the first experiment, the Workshop route, the
perception process, planning) are not started; B4 waits for H1, the step that hands the runner a
recording.
**Scope:** every call the lab makes to a model over a network: who may make it, with what key, how
it is recorded, and how a model's answer is evaluated.
**From:** the operator, 2026-12-25: "a generic gateway and then segments per capability inside",
and the operator's answers in [the arm plan](../wip/ARM-PLAN.md) ("Decided"), each stated where
it is used below.
**Context documents:** [RFC-0052](../rfc/RFC-0052-the-model-gateway.md) (the contracts),
[the gateway's draft pages](../wip/ARM-MODELGATE.md), [the first
experiment](../wip/ARM-GEMINI-EXPERIMENT.md).

## Context

The lab is about to call a cloud model for the first time from several places: the Workshop's
detections view, the arm plan's perception and planning (Gemini Robotics-ER 2 first), and the
navigator v2 plan's Track C for the LEGO robots. The robotics lab session agreed on 2026-12-25 that
there should be one route and one joint ADR-0028 amendment.

Today there is one model caller, Mission Control's `LlmPlanner` (`libs/missions/src/missions/
planner.py`). It is an OpenAI-compatible client; its key comes from `planner.json` (a literal key,
`api_key_env` or `api_key_file`). It records no call and has no budget. Without a decision each new
integration would pick its own route, key and record.

Three things in the repository make a model call different from any other call:

- **Keys.** A navigator's environment was a denylist of four names (`NOT_INHERITED` in
  `outpost_runner.remote`), and a key in an environment variable was one name it did not hold. It
  is now an allowlist, `runfile.childenv.inherit` (RFC-0053 part 2).
- **Evaluation.** [ADR-0028](ADR-0028-the-learning-lifecycle.md) decision 2 names a model by the
  SHA-256 of its files. A remote model has none, and a call to it changes with the provider.
- **Data.** A frame or a run's text leaves the lab.

## Decisions

1. **One library is the lab's route to a model.** Every model call goes through `libs/modelgate`
   (package `outpost_modelgate`, standard library only). **Mission Control's `LlmPlanner` moves
   onto it; no exemption** (Q12b: should Mission Control's planner use the gateway? Yes, no
   exemption; the operator,
   2026-12-25). `planner.json` loses its
   key. Mission Control may not import a library outside `robotgate`, `runfile` and `missions`, so
   it reaches the gateway over HTTP, through a `modelgate serve` proxy that holds the key. The proxy
   is a compose service beside Mission Control (the operator's answer to RFC-0053's Q25,
   2026-12-25), listening on the compose network only, with no published port; it is not on
   loopback ([RFC-0052](../rfc/RFC-0052-the-model-gateway.md) section 2.2 and open question 1).
2. **Segmented by capability.** A segment is a capability with a model-neutral typed request and
   answer, each with a `contract_version`: `vision` and `planning` now, `language` deferred to its
   own RFC. A model registers to segments through a thin adapter (prompt template, output parser,
   coordinate convention). No model's format reaches a caller.
3. **The routes** (Q12a: what route? LiteLLM plus a native adapter for ER 2): the homelab's
   LiteLLM by default, plus a native adapter for Gemini
   Robotics-ER 2, which no OpenAI-compatible route was found to serve. The adapter is untested.
4. **Every failure is a state.** A call that gives no answer returns `no_answer` with one reason
   from a closed list of seven (`timeout`, `over_budget`, `parse_failure`, `cache_miss`, `refused`,
   `unavailable`, `goal_ended`), never an exception in a control loop.
5. **Every call is recorded**, by the calling process (Q13b: who writes the record? The
   caller), with a record that holds no key and
   no header. A record reaches an official run as a part, merged by `TruthCopy.add_part`
   ([ADR-0022](ADR-0022-the-truth-rule.md)'s amendment of 2026-12-17).
6. **Keys and budgets** (Q13b: $5 per segment key, minted by the operator, the key in a file;
   the operator's answers of 2026-12-25 on who reads a key and on the tier). One LiteLLM virtual
   key per segment, minted by the operator, capped at $5 to start. Every key is a paid-tier key,
   for simulated and real frames alike; there is no free-tier key. The key sits in a file; the
   environment holds only its path; each caller reads only its own segment's file (the perception
   process, the Workshop's server, the experiment's command and the proxy), and no caller is a
   navigator. A canary test checks that no navigator's
   environment holds a gateway name or a name matching a key pattern. No key in a repository.
7. **A navigator reaches a model only through a perception process:** a program of the host
   service (the part of the lab that starts simulators and robots' programs) that holds the key,
   asks the model and answers the navigator over a socket. From the navigator the
   process is a sensor on a socket, like the OAK. Its network egress is a trust boundary this ADR
   accepts, and the import table (`scripts/check_boundaries.py`) says who may import the library:
   the Workshop, the perception process and the experiment's command; not `navcore`, the
   navigators, `outpost_host`, Mission Control or the runner.
8. **Replay is the only evaluable mode, for frozen-frame sets.** A remote model's identity is its
   sealed cache, a bundle named by its SHA-256; only a replay of it is evaluated or promoted. A
   live or closed-loop run is recorded and shown, never promoted.
9. **Simulator only.** A remote model is the simulator's
   ([ADR-0028](ADR-0028-the-learning-lifecycle.md)
   decision 6), never the last word (decision 4): an arm side checks a proposal before it acts.
10. **What may leave the lab** (Q11: may a cloud model be used, and what data may leave? Yes;
    simulator frames, and recorded real frames and run text on the paid tier only): simulator
    frames; recorded real frames and run text, all on Google's paid tier. **The people rule**
    (the operator's, 2026-12-25): a frame showing people is never sent to a cloud model. For now
    the Workshop asks the operator to confirm "no people in this frame" before a recorded or real
    frame is sent; without that the call is refused (RFC-0052 section 10).

## Relation to other decisions

- **[ADR-0022](ADR-0022-the-truth-rule.md) (the truth rule): not amended.** The perception process
  is a sensor the navigator asks; the truth is untouched. It never imports the runner or the host
  library, never reads the truth, and its prompts come from the goal and the profile, never the
  scene file. The perception unit's `FORBIDDEN_MODULES` row keeps the truth modules out, as
  `outpost_sensor`'s does (see "Review needed").
- **[ADR-0028](ADR-0028-the-learning-lifecycle.md) (learned models): to be amended, jointly** with
  the robotics lab session, in a document drafted separately
  ([the draft](ADR-0028-the-learning-lifecycle.md#amendment-of-2026-12-25-remote-models)). Decision
  2 (a model is its checksums)
  needs the sealed-cache identity; decision 6 (simulator only) is the reason a remote model
  cannot pass a real run's rehearsal. This ADR names the amendment and does not write it, and
  accepting this ADR does not accept the amendment: the operator decides that separately.
- **[ADR-0035](ADR-0035-a-robot-is-a-type-of-robot.md) (one navigator, plugins by capability):
  kept.** A model is reached as a capability, through a plugin or a sensor socket, in the one
  navigator; no robot gets its own route. Plugin names and the profile's `models` block gain a
  `remote@<sha8>` form (RFC-0052 section 4).
- **[ADR-0042](ADR-0042-one-sensor-viewer.md) (the sensor viewer): amended in two places,** each
  proposed in RFC-0052 section 9: decision 4's camera contract gains an image method
  and `CAMERA_CONTRACT` moves from 1 to 2 (the operator's answer to RFC-0053's Q14), and
  decision 8's channels gain a `calls` stream for the call record.

## Consequences

Positive:

- One route, one record, one budget: a loop cannot spend without limit, and a call can be shown.
- A model's answer has a typed shape no vendor format leaks into; a second model is an adapter.
- A navigator never holds a key.
- An evaluation of a remote model is repeatable, and says what it covers.

Negative:

- A new trust boundary (network egress from the perception process) and a second one in the
  Workshop's server, a server whose contract says nothing about either today.
- Replay-only evaluation meets ADR-0028 only for frozen-frame sets: a closed-loop run in a
  real-time simulator cannot be replayed, because the next frame never repeats. Such a run is
  never promoted.
- The planner's move changes a working path; Mission Control gains a dependency on the gateway's
  process or endpoint.
- The key file stops accidents, not code run by the same user, which can read the file or
  `/proc/<pid>/environ`.
- Several areas change: `runfile.sensors`, `runfile.profile`, the camera contract, the import
  table, the host service and Mission Control.

Neutral:

- The language segment is out until its own RFC; the debrief (RFC-0050) stays rule-based.
- Every default (timeouts, the image limit, the budget) is unmeasured, and says so.

## Alternatives considered

- **Exempt the planner.** Rejected by the operator (Q12b): an exempt planner keeps calling a model
  with no record and no budget.
- **LiteLLM only.** Rejected by the operator (Q12a): ER 2 could not be tried until a route is
  tested.
- **Direct to each provider.** Rejected: a key per provider and no shared budget.
- **No gateway; each integration decides.** Rejected: that is the state the ADR ends.
- **The library writes the record.** Rejected (Q13b): the library would need a boundary row for
  `runfile` and the truth modules forbidden to it; the caller writes, and the library imports
  nothing of the lab.
- **The key in an environment variable.** Rejected (Q13b): easier to leak; a denylist (the old
  `NOT_INHERITED`) misses the next name, and even the allowlist that replaced it is one guard
  where the key file is two.
- **Joint angles from the planning segment.** Not chosen (Q13c: the plan's recommendation, not yet
  answered by the operator): it ties the model to one arm and bypasses the reach checks; the
  segment returns tool poses.

## Review needed

- **The robotics lab session** reviews this ADR, and the import-table rows and call-record schema
  of RFC-0052, before anything is pushed.
- **A reviewer** is asked whether the reading under ADR-0022 above is right: the perception
  process is a sensor the navigator asks, so the truth rule is not amended.
