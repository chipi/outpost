"""The trainer service's HTTP edge (RFC-0057 step 5 review, M1): a malformed or negative Content-Length is 400 and never a handler blocked reading; a Host header that is
neither loopback nor the bound name is refused (a page that rebinds a name to 127.0.0.1 is not a client); a POST must say application/json (a cross-site form cannot).
Run: cd libs/trainhost && uv run python tests/test_http_guard.py"""

import json

from helpers import Checks, Lab

check = Checks("HTTP GUARD")
lab = Lab("trainhost-guard-")
port = lab.svc.server.server_address[1]
BODY = b'{"trainer":"this-laptop"}'


def post(path="/check", ctype="application/json", length=None, host=None, body=BODY):
    head = f"POST {path} HTTP/1.1\r\nHost: {host or '127.0.0.1:%d' % port}\r\nConnection: close\r\nContent-Type: {ctype}\r\nContent-Length: {len(body) if length is None else length}\r\n\r\n"
    return lab.raw(head.encode() + body)


def status(reply: bytes):
    return int(reply.split(b" ", 2)[1]) if reply.startswith(b"HTTP/") else reply


check("a good POST is answered", status(post()) == 200, post()[:40])
check("Content-Length -1: 400, not a handler blocked until the client gives up", status(post(length=-1)) == 400, post(length=-1)[:60])
check("Content-Length that is not a number: 400", status(post(length="12abc")) == 400)
check("Content-Length over the body limit: 413", status(post(length=10 ** 9)) == 413)
check("a Host that is neither loopback nor the bound name: 403 bad_host (GET too)", status(post(host="evil.example")) == 403 and b"bad_host" in post(host="evil.example")
      and status(lab.raw(b"GET /trainers HTTP/1.1\r\nHost: evil.example\r\nConnection: close\r\n\r\n")) == 403)
check("localhost and the bound address are loopback names", status(post(host=f"localhost:{port}")) == 200 and status(post(host="127.0.0.1")) == 200 and status(post(host=f"[::1]:{port}")) == 200)
check("a POST that says text/plain (a cross-site form can send nothing else): 415", status(post(ctype="text/plain")) == 415 and b"unsupported_media_type" in post(ctype="text/plain"))
check("... or says nothing of JSON in a form: 415", status(post(ctype="application/x-www-form-urlencoded")) == 415)
check("application/json with a charset is JSON", status(post(ctype="application/json; charset=utf-8")) == 200)
check("a body that is JSON but not an object: 400", status(post(body=b"[1]")) == 400)
lab.stop()
check.done()
