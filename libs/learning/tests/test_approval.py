"""The approval token (RFC-0057 step 5): an HMAC-SHA256 over the canonical JSON of {job_id, trainer, commit, usd_cap, gpu_hours_cap, ends_before, nonce, expires_at}, made
with the key in `approval_key_file`. `mint` makes one, `verify` holds it to a job: a good one, a wrong key, a tampered field, an expired one, a wrong trainer, commit,
cap or window, a malformed one; and the key file's own checks. The single-use nonce is the trainer service's (libs/trainhost's tests).
Run: cd libs/learning && uv run python tests/test_approval.py"""

import base64
import json
import os

from helpers import Checks, scratch
from learning import approval
from learning.errors import ApprovalRefused

check = Checks("APPROVAL")
tmp = scratch("learning-approval-")
KEY = "approval-test-key-not-a-secret"
JOB = dict(job_id="a" * 64, trainer="dgx", commit="c" * 40, usd_cap=5, gpu_hours_cap=3, ends_before="2026-12-27T23:20:00Z", action="submit")
NOW = 1_800_000_000


def refused(fn, *a, **kw):
    try:
        fn(*a, **kw)
        return None
    except ApprovalRefused as e:
        return e.code


token, claims = approval.mint(KEY, **JOB, now=NOW)
check("a token is ap1.<claims>.<mac>, and its claims are the nine fields, the nonce 32 hex digits, the expiry now + 15 minutes",
      token.startswith("ap1.") and token.count(".") == 2 and set(claims) == {"job_id", "trainer", "commit", "usd_cap", "gpu_hours_cap", "ends_before", "action", "nonce", "expires_at"}
      and len(claims["nonce"]) == 32 and claims["expires_at"] == NOW + 900 and all(claims[k] == v for k, v in JOB.items()), claims)
check("a token carries no key and no ASCII beyond base64url, dots and hex (it travels in a JSON body and a header)", KEY not in token and token.isascii() and " " not in token)
check("verify: the right key and the right job give the claims back", approval.verify(KEY, token, **JOB, now=NOW + 1) == claims)
check("two tokens for one job differ (a fresh nonce each)", approval.mint(KEY, **JOB, now=NOW)[1]["nonce"] != claims["nonce"])
check("a job with no cap and no window: the claims say null, and it verifies", approval.verify(KEY, approval.mint(KEY, job_id="b" * 64, trainer="t", commit="d" * 40, action="cancel", now=NOW)[0],
      job_id="b" * 64, trainer="t", commit="d" * 40, action="cancel", usd_cap=None, gpu_hours_cap=None, ends_before=None, now=NOW)["usd_cap"] is None)

check("a wrong key: bad_signature", refused(approval.verify, "another-test-key-not-a-secret", token, **JOB, now=NOW) == "bad_signature")


def body_of(t):
    return json.loads(base64.urlsafe_b64decode(t.split(".")[1] + "=="))


def resign_none(t, **over):
    """The token with a claim changed and the old mac kept: what an attacker holding no key can make."""
    doc = {**body_of(t), **over}
    raw = json.dumps(doc, sort_keys=True, separators=(",", ":")).encode()
    return ".".join([t.split(".")[0], base64.urlsafe_b64encode(raw).decode().rstrip("="), t.split(".")[2]])


for field, value in (("trainer", "laptop"), ("commit", "e" * 40), ("job_id", "f" * 64), ("usd_cap", 500), ("gpu_hours_cap", 300), ("ends_before", "2030-01-01T00:00:00Z"),
                     ("expires_at", NOW + 10 ** 9), ("action", "fetch"), ("nonce", "0" * 32)):
    check(f"a tampered {field}: bad_signature", refused(approval.verify, KEY, resign_none(token, **{field: value}), **JOB, now=NOW) == "bad_signature")
flipped = token[:-1] + ("0" if token[-1] != "0" else "1")
check("a changed last digit of the mac: bad_signature", refused(approval.verify, KEY, flipped, **JOB, now=NOW) == "bad_signature")

check("expired: at expires_at it is refused, a second before it is not", refused(approval.verify, KEY, token, **JOB, now=NOW + 900) == "expired"
      and refused(approval.verify, KEY, token, **JOB, now=NOW + 899) is None)
check("a token bound to another trainer: wrong_trainer", refused(approval.verify, KEY, token, **{**JOB, "trainer": "laptop"}, now=NOW) == "wrong_trainer")
check("... another commit: wrong_commit", refused(approval.verify, KEY, token, **{**JOB, "commit": "e" * 40}, now=NOW) == "wrong_commit")
check("... another job: wrong_job", refused(approval.verify, KEY, token, **{**JOB, "job_id": "e" * 64}, now=NOW) == "wrong_job")
check("... a higher usd cap, a gpu-hours cap that is gone, another window: wrong_caps, wrong_caps, wrong_window",
      [refused(approval.verify, KEY, token, **{**JOB, k: v}, now=NOW) for k, v in (("usd_cap", 50), ("gpu_hours_cap", None), ("ends_before", None))] == ["wrong_caps", "wrong_caps", "wrong_window"])
check("a token for submit used for cancel or fetch: wrong_action; an action the format does not have is bad_value at mint",
      [refused(approval.verify, KEY, token, **{**JOB, "action": a}, now=NOW) for a in ("cancel", "fetch")] == ["wrong_action"] * 2
      and refused(approval.mint, KEY, **{**JOB, "action": "delete"}) == "bad_value")
check("a cap of 5 and of 5.0 are one cap", refused(approval.verify, KEY, token, **{**JOB, "usd_cap": 5.0}, now=NOW) is None)

for label, t in (("none", None), ("empty", ""), ("not a string", 5), ("one part", "ap1"), ("a wrong version", token.replace("ap1.", "ap2.", 1)), ("claims not base64", "ap1.!!!.00"),
                 ("claims not JSON", "ap1." + base64.urlsafe_b64encode(b"nope").decode() + ".00"), ("a four-part token", token + ".x")):
    check(f"malformed ({label}): malformed", refused(approval.verify, KEY, t, **JOB, now=NOW) == "malformed", t)
extra = base64.urlsafe_b64encode(json.dumps({**claims, "scope": "all"}).encode()).decode()
check("a claim the format does not have: refused before any check of the key", refused(approval.verify, KEY, f"ap1.{extra}.{'0' * 64}", **JOB, now=NOW) == "malformed")
check("a mint with a ttl over an hour, or none, is refused", refused(approval.mint, KEY, **JOB, ttl_s=3601) == "bad_value" and refused(approval.mint, KEY, **JOB, ttl_s=0) == "bad_value")
check("a mint of a short job id, a short commit, a negative cap: bad_value", [refused(approval.mint, KEY, **{**JOB, k: v}) for k, v in (("job_id", "ab"), ("commit", "ab"), ("usd_cap", -1))] == ["bad_value"] * 3)

kf = tmp / "approval.key"
kf.write_text(KEY + "\n")
os.chmod(kf, 0o600)
check("load_key: a mode-0600 file of the user's gives the key", approval.load_key(kf) == KEY)
os.chmod(kf, 0o644)
check("load_key: a file others can read is refused (key_file), and the message holds no key", refused(approval.load_key, kf) == "key_file")
try:
    approval.load_key(kf)
except ApprovalRefused as e:
    check("... the message names the problem and not the key", KEY not in str(e) and "0600" in str(e), str(e))
check("load_key: no path is no_key, a relative path key_file", refused(approval.load_key, None) == "no_key" and refused(approval.load_key, "approval.key") == "key_file")
# no refusal carries the token, its claims or its mac in its text: a message is logged, shown in a page and sent back over HTTP
body_part, mac_part = token.split(".")[1], token.split(".")[2]
texts = []
for label, kw, tok in (("wrong key", dict(key="another-test-key-not-a-secret"), token), ("expired", dict(now=NOW + 10 ** 6), token), ("wrong trainer", dict(trainer="laptop"), token),
                       ("wrong commit", dict(commit="e" * 40), token), ("wrong job", dict(job_id="e" * 64), token), ("wrong caps", dict(usd_cap=1), token), ("wrong window", dict(ends_before=None), token),
                       ("wrong action", dict(action="fetch"), token), ("tampered", {}, resign_none(token, trainer="x")), ("malformed", {}, token + ".x"), ("bad mac", {}, token[:-4] + "0000")):
    args = {"key": KEY, **JOB, "now": NOW, **kw}
    key = args.pop("key")
    try:
        approval.verify(key, tok, **args)
        texts.append((label, "accepted"))
    except ApprovalRefused as e:
        texts.append((label, str(e)))
check("no refusal's text holds the token, its claims or its mac (so none is logged, shown or returned)", all(tok_text != "accepted" and token not in tok_text and body_part not in tok_text and mac_part not in tok_text
      and JOB["job_id"] not in tok_text for _, tok_text in texts), texts)
check.done()
