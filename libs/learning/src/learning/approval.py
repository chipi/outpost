"""The approval token (RFC-0057 section 4, step 5): the operator's go for one job, in a form a trainer service can check without calling Mission Control.

    ap1.<base64url of the canonical JSON of the claims>.<hex HMAC-SHA256 of that canonical JSON, keyed by the approval key>

    claims: {"job_id", "trainer", "commit", "usd_cap", "gpu_hours_cap", "ends_before", "action", "nonce", "expires_at"}

`usd_cap`, `gpu_hours_cap` and `ends_before` are null when the job has none; `action` is `submit`, `cancel` or `fetch`; `nonce` is 32 hex digits; `expires_at` is whole seconds since the epoch. Mission Control mints a
token on the operator's action; the trainer service verifies it against the job it holds (never the job the caller describes) and keeps the nonces it has accepted, so
one token is one use. The key is the content of `approval_key_file` (a mode-0600 file of the user's, read with the gateway library's `read_key_file`). The honest limit: any
process that can read that file can mint a token; the token stops a process that cannot (a local script, an agent), not one that can. A token names its action: a go for a submit does not cancel or fetch, and each is used once. Standard library only."""

import base64
import binascii
import hashlib
import hmac
import json
import re
import secrets
import time

from outpost_modelgate.canon import canonical_json
from outpost_modelgate.keyfile import KeyFileError, read_key_file

from .errors import ApprovalRefused

PREFIX = "ap1"
CLAIM_KEYS = ("job_id", "trainer", "commit", "usd_cap", "gpu_hours_cap", "ends_before", "action", "nonce", "expires_at")
ACTIONS = ("submit", "cancel", "fetch")
DEFAULT_TTL_S = 900
MAX_TTL_S = 3600
_JOB_ID = re.compile(r"[0-9a-f]{64}")
_COMMIT = re.compile(r"[0-9a-f]{40}")
_NONCE = re.compile(r"[0-9a-f]{32}")


def load_key(path) -> str:
    """The approval key in the file `path` names, or an ApprovalRefused whose message never holds the key."""
    if not path:
        raise ApprovalRefused("no_key", "the installation names no approval_key_file: no approval can be made or checked")
    try:
        return read_key_file(path)
    except KeyFileError as e:
        raise ApprovalRefused("key_file", f"the approval key file: {e}") from None


def _mac(key: str, claims: dict) -> str:
    return hmac.new(key.encode(), canonical_json(claims), hashlib.sha256).hexdigest()


def _cap(v) -> bool:
    return v is None or (isinstance(v, (int, float)) and not isinstance(v, bool) and v == v and abs(v) != float("inf") and v >= 0)


def mint(key: str, *, job_id: str, trainer: str, commit: str, action: str, usd_cap=None, gpu_hours_cap=None, ends_before=None, ttl_s: int = DEFAULT_TTL_S, now: float | None = None,
         nonce: str | None = None) -> tuple:
    """(token, claims) for one job. `ttl_s` is how long the token can be presented: 1 second to an hour."""
    if not (isinstance(job_id, str) and _JOB_ID.fullmatch(job_id)):
        raise ApprovalRefused("bad_value", "job_id must be a job's sha256")
    if not (isinstance(commit, str) and _COMMIT.fullmatch(commit)):
        raise ApprovalRefused("bad_value", "commit must be the full 40-digit commit")
    if action not in ACTIONS:
        raise ApprovalRefused("bad_value", f"action is one of {', '.join(ACTIONS)}, not {action!r}")
    if not (isinstance(trainer, str) and trainer):
        raise ApprovalRefused("bad_value", "trainer must name an entry")
    if not (_cap(usd_cap) and _cap(gpu_hours_cap)) or not (ends_before is None or isinstance(ends_before, str)):
        raise ApprovalRefused("bad_value", "usd_cap and gpu_hours_cap are numbers of 0 or more or none, ends_before a UTC time or none")
    if not (isinstance(ttl_s, int) and not isinstance(ttl_s, bool) and 1 <= ttl_s <= MAX_TTL_S):
        raise ApprovalRefused("bad_value", f"ttl_s is 1 to {MAX_TTL_S} seconds, not {ttl_s!r}")
    claims = {"job_id": job_id, "trainer": trainer, "commit": commit, "usd_cap": usd_cap, "gpu_hours_cap": gpu_hours_cap, "ends_before": ends_before,
              "action": action, "nonce": nonce or secrets.token_hex(16), "expires_at": int((time.time() if now is None else now) + ttl_s)}
    body = base64.urlsafe_b64encode(canonical_json(claims)).decode().rstrip("=")
    return f"{PREFIX}.{body}.{_mac(key, claims)}", claims


def parse(token) -> tuple:
    """(claims, mac) of a token's text, or ApprovalRefused('malformed'). Nothing here says whether the mac is right."""
    if not isinstance(token, str) or token.count(".") != 2:
        raise ApprovalRefused("malformed", f"an approval is {PREFIX}.<claims>.<mac>")
    prefix, body, mac = token.split(".")
    if prefix != PREFIX or not re.fullmatch(r"[0-9a-f]{64}", mac):
        raise ApprovalRefused("malformed", f"an approval is {PREFIX}.<claims>.<mac of 64 hex digits>")
    try:
        claims = json.loads(base64.urlsafe_b64decode(body + "=" * (-len(body) % 4)))
    except (ValueError, binascii.Error):
        raise ApprovalRefused("malformed", "the approval's claims are not base64 JSON") from None
    if not (isinstance(claims, dict) and set(claims) == set(CLAIM_KEYS) and isinstance(claims["job_id"], str) and _JOB_ID.fullmatch(claims["job_id"])
            and isinstance(claims["nonce"], str) and _NONCE.fullmatch(claims["nonce"]) and isinstance(claims["expires_at"], int) and not isinstance(claims["expires_at"], bool)
            and isinstance(claims["trainer"], str) and isinstance(claims["commit"], str) and _cap(claims["usd_cap"]) and _cap(claims["gpu_hours_cap"])
            and (claims["ends_before"] is None or isinstance(claims["ends_before"], str)) and claims["action"] in ACTIONS):
        raise ApprovalRefused("malformed", f"the approval's claims must be exactly {', '.join(CLAIM_KEYS)}, each of its own kind")
    return claims, mac


def verify(key: str, token, *, job_id: str, trainer: str, commit: str, action: str, usd_cap=None, gpu_hours_cap=None, ends_before=None, now: float | None = None) -> dict:
    """The claims of `token` when it was made with `key`, has not expired and is bound to this job, trainer, commit, caps and window; else ApprovalRefused. The caller keeps
    the nonce: this function cannot know that one was used."""
    claims, mac = parse(token)
    if not hmac.compare_digest(mac.encode(), _mac(key, claims).encode()):
        raise ApprovalRefused("bad_signature", "the approval was not made with this installation's approval key, or a field of it was changed")
    if (time.time() if now is None else now) >= claims["expires_at"]:
        raise ApprovalRefused("expired", "the approval has expired: ask for a new go")
    for field, want, code in (("job_id", job_id, "wrong_job"), ("trainer", trainer, "wrong_trainer"), ("commit", commit, "wrong_commit"), ("action", action, "wrong_action"),
                              ("usd_cap", usd_cap, "wrong_caps"), ("gpu_hours_cap", gpu_hours_cap, "wrong_caps"), ("ends_before", ends_before, "wrong_window")):
        if claims[field] != want:
            raise ApprovalRefused(code, f"the approval was given for another {field.replace('_', ' ')} than this job's")
    return claims
