"""RFC-0052: one typed call, in, answered or not, never raising for a failure of the model, the network or the request.

`Gateway.call` returns (answer or no-answer, call record). The caller writes the record; the library writes nothing. The key
is an argument: nothing here reads the environment or a file for one."""

import base64
import binascii
import json
import time

from . import contract
from .adapters import ADAPTERS
from .canon import request_sha256, sha256_hex
from .passthrough import cap_text
from .redact import redact
from .transport import CallFailure, ParseFailure, failure_for_status, post_json


def _audit_hash(request) -> str:
    """A hash for a request too malformed for a cache key; it only names the refusal."""
    try:
        doc = json.loads(json.dumps(request, default=str))
        if isinstance(doc, dict) and isinstance(doc.get("frame"), dict):
            doc["frame"].pop("data", None)
        return sha256_hex(json.dumps(doc, sort_keys=True, separators=(",", ":")).encode())
    except Exception:
        return sha256_hex(b"")


def _frame_echo(request):
    f = request.get("frame") if isinstance(request, dict) else None
    f = f if isinstance(f, dict) else {}
    ident, at = f.get("id"), f.get("captured_at_ns")
    if isinstance(ident, str) and contract.is_int(at):
        return ident, at
    return None, None


def _key_problem(key):
    if not isinstance(key, str) or not key:
        return "no key was given for a live call"
    if not key.isascii() or any(not c.isprintable() or c.isspace() for c in key):
        return "the key holds a character a header cannot carry"
    return None


def _number(text):
    try:
        v = float(text)
    except (TypeError, ValueError):
        return None
    return v if v == v and abs(v) != float("inf") else None


def _meta(usage, h):
    cost = usage["cost_usd"] if usage["cost_usd"] is not None else _number(h.get("x-litellm-response-cost"))
    found = {"cost_usd": cost, "key_spend_usd": _number(h.get("x-litellm-key-spend")),
             "key_max_budget_usd": _number(h.get("x-litellm-key-max-budget")), "served_model": h.get("x-litellm-model-name")}
    return {k: v for k, v in found.items() if v is not None}


class Gateway:
    def __init__(self, registry, cache=None, *, clock_ns=time.time_ns, monotonic_ns=time.monotonic_ns):
        self.registry = registry
        self.cache = cache
        self._clock_ns = clock_ns
        self._mono_ns = monotonic_ns

    def call(self, request, *, key=None, meta=None):
        """(answer or no-answer, call record); it does not raise. A dict passed as `meta` is filled with what the reply gave
        beyond the record: cost_usd (usage.cost, else LiteLLM's x-litellm-response-cost header), key_spend_usd,
        key_max_budget_usd and served_model; each only when the reply gave it. cost_usd and served_model are also in the record."""
        ctx, early = self._guarded_prepare(request, key)
        if early:
            return early
        try:
            if ctx["req"]["mode"] == "replay":
                return self._replay(ctx)
            out = self._live(ctx, key)
        except Exception:
            return self._failed(ctx, "unavailable")
        if meta is not None:
            meta.update(ctx["meta"])
        return out

    def goal_ended(self, request, *, started_at_ns):
        """The call the caller cut because the goal's recording stopped, as the no-answer RFC-0052 section 1.1 names.

        The library does not know a goal: the caller that abandons a call in flight records it here, with the time it began."""
        ctx, early = self._guarded_prepare(request, None, need_key=False)
        if early:
            return early
        ctx["t0"] = self._mono_ns() - (self._clock_ns() - started_at_ns)
        ctx["started"] = started_at_ns
        return self._finish(ctx, "no_answer", "goal_ended", detail="the call was still in flight when the goal's recording stopped")

    def _context(self, request, key):
        return {"started": self._clock_ns(), "t0": self._mono_ns(), "secrets": (key,) if isinstance(key, str) else (),
                "raw": "", "tokens": (None, None), "src": request if isinstance(request, dict) else {},
                "req": None, "entry": None, "adapter": None, "sha": None, "image_sha": None, "prompt": "", "meta": {}}

    def _guarded_prepare(self, request, key, need_key=True):
        ctx = self._context(request, key)
        try:
            return self._prepare(request, key, need_key, ctx)
        except Exception:
            ctx.update(req=None, entry=None, adapter=None, sha=_audit_hash(request), image_sha=None)
            return None, self._failed(ctx, "refused", "the request could not be processed")

    def _failed(self, ctx, reason, detail="the call failed inside the gateway"):
        """The no-answer for an error nobody planned for. Its detail is fixed text: an exception's own text could carry a key."""
        try:
            return self._finish(ctx, "no_answer", reason, detail=detail)
        except Exception:
            ctx.update(req=None, entry=None, adapter=None, src={}, raw="", meta={})
            return self._finish(ctx, "no_answer", reason, detail=detail)

    def _prepare(self, request, key, need_key, ctx):
        """(context, None) for a call that may go on, else (None, its refusal)."""

        def refuse(why):
            return None, self._finish(ctx, "no_answer", "refused", detail=why)

        req, why = contract.validate_request(request)
        if why:
            ctx["sha"] = _audit_hash(request)
            return refuse(why)
        entry, why = self.registry.resolve(req["segment"], req.get("model"))
        if why:
            ctx.update(sha=_audit_hash(request), req=req)
            return refuse(why)

        adapter = ADAPTERS[entry.adapter]
        ctx.update(req=req, entry=entry, adapter=adapter, prompt=adapter.prompt_template_version(req["segment"], entry.coords))
        try:
            image = base64.b64decode(req["frame"]["data"], validate=True)
        except (binascii.Error, ValueError):
            ctx["sha"] = _audit_hash(request)
            return refuse("frame.data is not valid base64")
        if not image:
            ctx["sha"] = _audit_hash(request)
            return refuse("frame.data holds no image")
        ctx["image_sha"] = sha256_hex(image)
        ctx["sha"] = request_sha256(segment=req["segment"], model=entry.alias, provider_model_id=entry.provider_model_id,
                                    prompt_template_version=ctx["prompt"], settings=entry.settings,
                                    body=contract.request_body(req), image_sha256=ctx["image_sha"])
        why = self._rule(req, entry, image)
        if why:
            return refuse(why)
        if need_key and req["mode"] == "live":
            why = _key_problem(key)
            if why:
                return refuse(why)
        return ctx, None

    @staticmethod
    def _rule(req, entry, image):
        f = req["frame"]
        if req["segment"] == "planning.propose" and req["constraints"]["pose_frame"] != "base":
            return "constraints.pose_frame is not base; a pose in another frame would carry the scene to the model"
        if f["origin"] != "sim" and f.get("people_checked") is not True:
            return (f"frame {f['id']} is of origin {f['origin']} without people_checked: true; a frame showing people is "
                    "never sent to a cloud model")
        # the declared size is trusted and the image's headers are not parsed: the limit stops a caller's mistake, not a liar
        side = max(f["width"], f["height"])
        if side > entry.max_side_px:
            return f"frame {f['id']} is {side} px on its longest side; the limit for {entry.alias} is {entry.max_side_px} px"
        if len(image) > entry.max_bytes:
            return f"frame {f['id']} is {len(image)} bytes; the limit for {entry.alias} is {entry.max_bytes} bytes"
        return None

    def _replay(self, ctx):
        found = self.cache.lookup(ctx["sha"]) if self.cache is not None else None
        if found is None:
            where = "the sealed cache holds" if self.cache is not None else "no sealed cache is loaded; there is"
            return self._finish(ctx, "no_answer", "cache_miss", mode="replay",
                                detail=f"replay: {where} no answer for {ctx['sha'][:12]}")
        return self._finish(ctx, "answer", None, mode="replay", result=found)

    def _live(self, ctx, key):
        req, entry, adapter = ctx["req"], ctx["entry"], ctx["adapter"]
        stage = "send"
        try:
            url, headers, body = adapter.wire(entry, req, key)
            status, raw, headers = post_json(url, headers, body, entry.timeout_for(req["segment"]))
            ctx["meta"] = _meta({"cost_usd": None}, headers)
            if not 200 <= status < 300:
                raise failure_for_status(status, raw, ctx["secrets"])
            stage = "read"
            ctx["raw"] = raw.decode("utf-8", "replace")
            text, usage = adapter.read(raw)
            ctx["tokens"] = (usage["tokens_in"], usage["tokens_out"])
            ctx["meta"] = _meta(usage, headers)
            return self._finish(ctx, "answer", None, result=adapter.parse(req, text, entry))
        except CallFailure as f:
            return self._finish(ctx, "no_answer", f.reason, detail=f.detail)
        except ParseFailure as p:
            return self._finish(ctx, "no_answer", "parse_failure", detail=p.detail)
        except Exception:
            if stage == "read":
                return self._finish(ctx, "no_answer", "parse_failure", detail="the reply could not be read")
            return self._finish(ctx, "no_answer", "unavailable", detail="the call failed inside the gateway")

    def _finish(self, ctx, status, reason, *, detail="", mode=None, result=None):
        req, entry, adapter = ctx["req"], ctx["entry"], ctx["adapter"]
        mode = mode or (req["mode"] if req else "live")
        latency = (self._mono_ns() - ctx["t0"]) // 1_000_000
        tin, tout = ctx["tokens"]
        summary = contract.call_summary(mode=mode, status=status, reason=reason, request_sha256=ctx["sha"],
                                        image_sha256=ctx["image_sha"], latency_ms=latency, tokens_in=tin,
                                        tokens_out=tout, started_at_ns=ctx["started"])
        src = ctx["src"]
        segment = src.get("segment") if isinstance(src.get("segment"), str) else ""
        if status == "answer":
            doc = contract.answer_doc(req, entry.alias, result, summary)
            answer = {k: v for k, v in doc.items() if k != "call"}
        else:
            detail = redact(detail, ctx["secrets"])
            fid, at = _frame_echo(src)
            doc = contract.no_answer_doc(segment, reason, detail, fid, at, summary)
            answer = {k: v for k, v in doc.items() if k != "call"}
        cap = entry.response_cap if entry else 0
        raw, truncated = cap_text(redact(ctx["raw"], ctx["secrets"]), cap) if reason in (None, "parse_failure") \
            else ("", False)
        record = contract.call_record(
            summary, segment=segment, model=entry.alias if entry else str(src.get("model", "")),
            provider_model_id=entry.provider_model_id if entry else "", settings=dict(entry.settings) if entry else {},
            prompt_template_version=ctx["prompt"], parser_version=adapter.parser_version if adapter else "",
            request=contract.request_body(req) if req else {}, response_raw=raw, answer=answer,
            response_truncated=truncated, cost_usd=ctx["meta"].get("cost_usd"), served_model=ctx["meta"].get("served_model"))
        return doc, record
