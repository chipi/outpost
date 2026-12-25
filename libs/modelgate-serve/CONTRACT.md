# modelgate serve: the model proxy's contract

The proxy of [RFC-0052](../../docs/rfc/RFC-0052-the-model-gateway.md) section 2.2 (wire table) and
2.3 (the record), decided as its own unit by the operator on 2026-12-25. **Built** here: the proxy,
its ledger and a stand-in. **Not built**: its compose service, its container, its deploy, Mission
Control's side (`planner.json`'s `token_file`, the headers read on a 200). Nothing here is wired
into `make ci-fast` or `make ci`.

Mission Control reaches it over HTTP only. Python: `outpost_modelgate_serve`, a uv project of its
own (`libs/modelgate-serve`), importing `runfile` and `outpost_modelgate` and no other unit
(`scripts/check_boundaries.py`; the truth's modules of `runfile` are forbidden to it).

## The stand-in, for the sessions that build against it

```sh
make modelgate-standin STATE=<a folder under your TMPDIR> PORT=4010
# or, from libs/modelgate-serve:  uv run python -m outpost_modelgate_serve.standin --dir <folder> --port 4010
```

It starts a fake LiteLLM on 127.0.0.1 (a random port) and the real proxy on `127.0.0.1:PORT`, and
prints the values for `planner.json`. In `STATE` it writes `key` and `token` (mode 0600, kept if
they exist, so a `planner.json` stays valid across restarts), `config.json` and `ledger/`. The key
is the fake's own; no real key exists and nothing leaves loopback. A `planner.json` for it:

```json
{"base_url": "http://127.0.0.1:4010/v1", "model": "goals", "timeout_s": 8, "token_file": "<STATE>/token"}
```

The fake answers `{"goals": []}` as a chat completion with usage (120 and 8 tokens), cost `0.0004`
and a served model. The last user message picks another behaviour: `standin:over_budget` (provider
429, answered 429), `standin:unavailable` (provider 500, answered 502), `standin:timeout` (the fake
outlasts the 5 s provider timeout, answered 504; the stand-in's `client_timeout_s` is 8),
`standin:echo-key` (a provider 401 that echoes the key, answered 502 with the key removed). Stop it
with SIGINT or SIGTERM (it closes the ledger file). The proxy's own tests run the same fake: `make
test-modelgate-serve`.

## Routes

| Method and path | Answer |
| --- | --- |
| `POST /v1/chat/completions` | the call, below |
| `GET /healthz` | 200 `{"status": "ok", "version": "<the proxy's version>"}`; no authorization, no ledger record |
| anything else, any method | 404 `{"error": {"type": "not_found", ...}}` |

Replies close the connection (HTTP/1.0). No retry: the proxy sends one request to LiteLLM for a
call.

## The call

- **Authorization:** `Authorization: Bearer <shared token>`. The token is read from `token_file`
  once, when the proxy starts, and compared in constant time. A missing or wrong one is **401**
  (`{"error": {"type": "unauthorized"}}`), with no call to LiteLLM and no ledger record. The token
  is never sent to LiteLLM.
- **Size:** a `Content-Length` over 1 MiB (1,048,576 bytes) is **413** `request_too_large`; a
  request with no `Content-Length` is 400 `refused`.
- **Body:** the body `LlmPlanner` sends today: `model`, `messages`, and any other field
  (`temperature`), which are forwarded as given. `model` must be the configured `alias`; any other
  (a provider's own id, `provider_model_id` included) is **400** `refused`, never forwarded. The
  first message must be a system message with text content (RFC-0052 section 2.3), else 400
  `refused`. `stream: true` is 400 `refused` (not in the RFC; the proxy answers whole replies).
- **Forwarded:** `POST <base_url>/chat/completions` with the body as received but `model` replaced
  by `provider_model_id`, and `Authorization: Bearer <the segment's key>`, read from `key_file` with
  `outpost_modelgate.keyfile` (mode 0600, owned by the proxy's user) for each call. A key file the
  reader refuses is a no-answer `unavailable`. Redirects and proxy variables are not followed.
- **200:** the provider's body unchanged, byte for byte, `Content-Type: application/json`.
- **A no-answer:** `{"error": {"type": "<reason>", "message": "<detail, redacted>"}}`, status by
  reason:

| Reason | Status | When |
| --- | --- | --- |
| `refused` | 400 | the alias, the first message, `stream`, or a body that is not a JSON object |
| `over_budget` | 429 | LiteLLM's budget reply (`outpost_modelgate.transport.is_budget_reply`) |
| `timeout` | 504 | no complete reply within `provider_timeout_s` |
| `unavailable` | 502 | a refused connection, any other non-2xx from LiteLLM, an unreadable key file |

`parse_failure`, `cache_miss` and `goal_ended` do not occur. The message never holds the key, its
last four characters, the token, a `Bearer <token>` or an `sk-` token: they are removed before the
text is written to the reply or the ledger (`outpost_modelgate.redact`).

## Headers

`X-Outpost-Request-Sha256` (the audit hash of RFC-0052 section 2.3, hex), `X-Outpost-Prompt-Sha256`
(`sha256:` and the hex of the system message, the value of the record's `prompt_template_version`
and RFC-0053's `prompt_sha256`) and `X-Outpost-Call-Status` (`answer` or `no_answer`): on **every
reply to a call that has a ledger record**, 200 and no-answers alike. A reply with no record has
none: 401, 404, 413, a body that is not a JSON object or has no system message (nothing to hash),
and `/healthz`.

## The ledger

One MCAP file for each start of the proxy, `<ledger_dir>/modelgate-<UTC time>-<ns>-<pid>.mcap`,
created exclusive (never reopened), the folder mode 0700 and the file 0600. Metadata
`outpost.recording`: `sensor` `modelgate`, `kind` `record`, `reader.program` `modelgate`,
`reader.version` (the proxy's version), `started_at_ns`. One channel, topic `/modelgate/calls`,
schema `outpost.ModelCall` (`runfile.modelcallmsg`), protobuf. One message for each call that passed
authorization and has a hashable body: an answer, a no-answer, a refusal for its alias; its log time
is its completion time. Records are `outpost_modelgate.passthrough_record`'s (RFC-0052 section 2.3):
`segment` `language.goals`, `parser_version` `passthrough`, `answer` null, `request` `{messages,
settings}`, `response_raw` the provider's reply (redacted, capped at 64 KiB with
`response_truncated`; empty on a no-answer), tokens, `cost_usd` and `served_model` when the reply
gives them. No header and no key is written. The file has no chunks and is synced after each record,
so `runfile.mcapio.PartFollower` reads it while the proxy runs (no footer yet) and
`runfile.sensors.part_entry` accepts it (`program` `modelgate`). The file holds the planner's
messages, which carry the site's layout text.

A failed ledger write is printed to stderr (the exception's type only) and the reply still goes: the
call was made and billed.

## Config: one JSON file

`modelgate serve --config FILE`. Paths only: no key or token value is in it, and a key the table
does not define is refused.

| Key | Required | Default | Meaning |
| --- | --- | --- | --- |
| `base_url` | yes | | LiteLLM, up to where `/chat/completions` begins (`http://litellm:4000/v1`); https, or http to a loopback, private or lab-network host |
| `alias` | yes | | the `language.goals` registry alias; what `model` must be |
| `provider_model_id` | no | the alias | the name LiteLLM knows it by; also in the record |
| `key_file` | yes | | absolute path, the segment's key |
| `token_file` | yes | | absolute path, the shared token (the same file as `planner.json`'s `token_file`) |
| `ledger_dir` | yes | | absolute path, the folder of ledger files (a mounted volume) |
| `client_timeout_s` | yes | | **must equal Mission Control's `planner.json` `timeout_s`** (or its default 30); the proxy cannot read that file, so a mismatch is not caught: a value larger than Mission Control's lets the client give up first on a call the proxy still bills; a smaller one only shortens the provider's deadline |
| `provider_timeout_s` | no | 25 | the deadline for the whole call to LiteLLM; must be at least 1 s below `client_timeout_s` or the proxy does not start. 25 sits under Mission Control's default `LLM_TIMEOUT_S` of 30 |
| `listen_host`, `listen_port` | no | `127.0.0.1`, 4010 | the compose config sets `0.0.0.0` explicitly; the default is loopback |

Environment: none. The proxy reads no variable; the key, the token and the ledger are the three
files above. The proxy refuses to start if the token file or the key file is unreadable (a missing
file, a mode other than 0600, another owner, anything but the key and a newline).

## Tests

`make test-modelgate-serve`: every row of the wire table; a 401 that writes no record; a provider
error echoing the key, redacted in the reply and the ledger; a provider timeout giving 504 below the
client's timeout; the ledger's metadata and records; `PartFollower` over a ledger with no footer and
`part_entry`; the config's refusals; the stand-in command started and stopped as a subprocess.

## Limits and shutdown

- **Allowed body fields:** `model`, `messages`, `stream` (only `false`, and it is not forwarded) and
  the settings `temperature`, `max_tokens`, `top_p`, `response_format`, `seed`, `stop`. Any other
  field (`fallbacks`, `api_base`, `api_key`, `metadata`, `models`, `tools`) is 400 `refused`, named
  by key only, never forwarded and never recorded.
- **Unhashable bodies:** the record and its hashes are built before anything is sent. A body that
  has no canonical JSON form (a lone surrogate, NaN, Infinity) is 400 `refused`: nothing is
  forwarded or billed, and no record is written.
- **Slow clients:** every read of the request has a 15 s timeout, and the whole request (line,
  headers, body) must arrive within 15 s, after which the connection is cut; a client that sends a
  byte every few seconds holds no slot past that. A request without the token has at most 64 KiB of
  its body read before the 401.
- **Concurrency:** at most 32 connections are served at once; the next gets 503 `unavailable`,
  written without reading its request, and is closed.
- **Shutdown (SIGINT, SIGTERM):** the proxy stops accepting, waits up to `provider_timeout_s` + 2 s
  for calls in flight to finish and be recorded, then finishes the ledger file. From the moment
  shutdown begins, a request that has not yet started its call is answered 503 and never forwarded.
- **Counts in the record are 64-bit integers** (`runfile.modelcallmsg.encode` refuses any other);
  the JSON-text fields carry ASCII escapes, so any string the gateway accepts round-trips.
- **The token** must be at least 32 characters; the proxy does not start with a shorter one.
