"""Per-client tokens (RFC-0014 §3.9, step 7). In v1 the tailnet is the authentication and any client may name itself. When tokens are
required (`mission-control serve --require-tokens`), every call but STOP, the health check and the page's own files carries a token,
and the token names the client: the lease, the event stream and the goal run's record say who commanded, and a client cannot name
itself something else. A token can be revoked at any time and STOP stays open to everybody, revoked tokens included: a refused STOP
risks a collision (RFC-0017 §3.4).

A token is `mc_` and 32 characters of randomness. Only its SHA-256 is stored; the token is shown once, when it is made.

A token may carry a scope (RFC-0053 part 5, step 0): a limit on what it may do. No scope is no limit, which is what every token made before
scopes has. The first scope, `no-real`, cannot run a goal, drive, calibrate or choose an environment that moves the real robot; STOP is
open to it as to everybody."""

import hashlib
import secrets
import time

from .errors import ApiError, conflict, invalid, not_found

PREFIX = "mc_"
NO_REAL = "no-real"
SCOPES = (NO_REAL,)                # the limits a token may be made with, over HTTP or on the host
APPROVER = "approver"              # not a limit: the right to give the go for a training job (RFC-0057 step 5). Only the host's `mission-control token create --approver` grants it; no HTTP call does


def _hash(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


class Tokens:
    def __init__(self, store, wall=time.time):
        self.store, self._wall = store, wall

    def create(self, client, scope=None) -> tuple:
        """(id, token): the token is not kept, only its hash. `scope` is one of SCOPES, or None for no limit."""
        if not isinstance(client, str) or not client.strip():
            raise invalid("client is the name this token speaks as: a non-empty string")
        if scope is not None and scope not in SCOPES:
            raise invalid(f"scope is one of {', '.join(SCOPES)}, or absent for a token with no limit", "bad_scope")
        token = PREFIX + secrets.token_urlsafe(24)
        tid = self.store.execute("INSERT INTO tokens (client, hash, created_at, scope) VALUES (?,?,?,?)", (client.strip(), _hash(token), self._wall(), scope))
        return tid, token

    def create_approver(self, client) -> tuple:
        """(id, token) for a token with the approver scope. Called by the host's command line and by tests, never by a route: POST /tokens cannot reach it."""
        if not isinstance(client, str) or not client.strip():
            raise invalid("client is the name this token speaks as: a non-empty string")
        token = PREFIX + secrets.token_urlsafe(24)
        tid = self.store.execute("INSERT INTO tokens (client, hash, created_at, scope) VALUES (?,?,?,?)", (client.strip(), _hash(token), self._wall(), APPROVER))
        return tid, token

    def lookup(self, token) -> tuple | None:
        """(client, scope) of a token, or None for a token that is not known or was revoked."""
        if not isinstance(token, str) or not token.startswith(PREFIX):
            return None
        row = self.store.one("SELECT client, scope, revoked_at FROM tokens WHERE hash = ?", (_hash(token),))
        return (row["client"], row["scope"]) if row and row["revoked_at"] is None else None

    def verify(self, token) -> str | None:
        """The client a token names, or None for a token that is not known or was revoked."""
        found = self.lookup(token)
        return found[0] if found else None

    def list(self) -> list:
        return [{"id": r["id"], "client": r["client"], "scope": r["scope"], "created_at": r["created_at"], "revoked_at": r["revoked_at"]}
                for r in self.store.all("SELECT id, client, scope, created_at, revoked_at FROM tokens ORDER BY id")]

    def client_of(self, tid) -> str | None:
        row = self.store.one("SELECT client FROM tokens WHERE id = ?", (tid,)) if isinstance(tid, int) else None
        return row["client"] if row else None

    def revoke(self, tid) -> dict:
        row = self.store.one("SELECT * FROM tokens WHERE id = ?", (tid,)) if isinstance(tid, int) else None
        if row is None:
            raise not_found("token", tid)
        if row["revoked_at"] is not None:
            raise conflict("already_revoked", f"token {tid} was revoked already")
        self.store.execute("UPDATE tokens SET revoked_at = ? WHERE id = ?", (self._wall(), tid))
        return next(t for t in self.list() if t["id"] == tid)

    def active(self) -> int:
        return self.store.one("SELECT COUNT(*) AS n FROM tokens WHERE revoked_at IS NULL")["n"]


def scope_forbids_real(what: str) -> ApiError:
    return ApiError(403, "scope_forbids_real", f"this token's scope is {NO_REAL}: it cannot {what} (a simulator is open to it)", scope=NO_REAL)


def unauthorized(message: str = "this call needs a token: Authorization: Bearer mc_... (or ?token= for the event stream)") -> ApiError:
    return ApiError(401, "unauthorized", message)


def scope_forbids_approval(verb: str = "give the go for a training job") -> ApiError:
    return ApiError(403, "scope_forbids_approval", f"this token's scope is {NO_REAL}: it cannot {verb} (that is the operator's own action)", scope=NO_REAL)


def approver_required(what: str = "the go for a training job") -> ApiError:
    return ApiError(403, "approver_required", f"{what} needs a token with the approver scope, which only the host can make: "
                    "mission-control token create --client NAME --approver --out FILE (a process running as the operator can run it)", scope=APPROVER)


def scope_not_grantable(scope: str) -> ApiError:
    return ApiError(403, "scope_not_grantable", f"the scope {scope!r} is never granted over HTTP, whoever asks: on the host run mission-control token create --approver", scope=scope)
