"""`modelgate serve`: every row of RFC-0052 section 2.2's wire table, the ledger, redaction, a provider timeout, and the unit's boundary with runfile.
Everything runs on 127.0.0.1 against a fake LiteLLM; no key is real."""

import hashlib
import json
import os
import threading
from unittest import mock
import re
import signal
import socket
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path

from outpost_modelgate import canon
from outpost_modelgate_serve import __version__, cli, config as cfg, server
from outpost_modelgate_serve.standin import FakeLiteLLM
from runfile import mcapio, modelcallmsg, sensors

from rig import KEY, SYSTEM, TOKEN, Rig, chat


def records(path):
    """(the file's metadata, [(topic, log time, record, decoded message)]): read as the Observatory's part reader does, so a file with no footer reads too."""
    pf = mcapio.PartFollower(path)
    out = [(g[0], g[1], modelcallmsg.decode_record(g[4]), modelcallmsg.decode(g[4])) for g in pf.poll()]
    assert pf.take_errors() == []
    return pf.meta, out


class Base(unittest.TestCase):
    rig_args = {}

    def setUp(self):
        self.rig = Rig(**self.rig_args)
        self.addCleanup(self.rig.stop)

    def last(self):
        return records(self.rig.ledger_files()[-1])[1][-1][2]

    def count(self):
        return self.rig.proxy.ledger.count


class TestWire(Base):
    def test_routes(self):
        s, h, b = self.rig.call("GET", "/healthz", token=None)
        self.assertEqual((s, json.loads(b)), (200, {"status": "ok", "version": __version__}))
        self.assertEqual(self.count(), 0)
        self.assertFalse(any(k.startswith("x-outpost") for k in h))
        for method, path in (("GET", "/"), ("GET", "/v1/models"), ("POST", "/v1/models"), ("GET", "/v1/chat/completions"), ("PUT", "/v1/chat/completions"),
                             ("DELETE", "/v1/chat/completions"), ("POST", "/healthz"), ("GET", "/healthz/x"), ("POST", "/v1/chat/completions/x")):
            s, _, b = self.rig.call(method, path, chat() if method in ("POST", "PUT") else None)
            self.assertEqual(s, 404, (method, path))
            self.assertEqual(json.loads(b)["error"]["type"], "not_found")
        self.assertEqual((len(self.rig.fake.requests), self.count()), (0, 0))

    def test_unauthorised_is_401_with_no_call_and_no_record(self):
        for token, headers in ((None, None), ("wrong-token", None), ("", None), (TOKEN + "x", None), (None, {"Authorization": f"Basic {TOKEN}"}),
                               (None, {"Authorization": TOKEN})):
            s, h, b = self.rig.chat(token=token, headers=headers)
            self.assertEqual(s, 401, (token, headers))
            self.assertEqual(json.loads(b)["error"]["type"], "unauthorized")
            self.assertFalse(any(k.startswith("x-outpost") for k in h))
        self.assertEqual((len(self.rig.fake.requests), self.count()), (0, 0))

    def test_unauthorised_big_body_still_401_and_no_record(self):
        try:
            s, _, _ = self.rig.chat(raw=b"x" * (2 * 1024 * 1024), token="nope")
            self.assertEqual(s, 401)
        except OSError:      # the unauthorised body is read only up to a bound, then the connection closes: a reset is a fair answer
            pass
        self.assertEqual((self.count(), len(self.rig.fake.requests)), (0, 0))

    def test_body_over_1_mib_is_413_and_never_forwarded(self):
        s, _, b = self.rig.chat(raw=b'{"model": "goals", "pad": "' + b"x" * (1024 * 1024) + b'"}')
        self.assertEqual((s, json.loads(b)["error"]["type"]), (413, "request_too_large"))
        self.assertEqual(len(self.rig.fake.requests), 0)

    def test_other_model_is_400_refused_never_forwarded(self):
        for model in ("provider-goals", "gpt-4o", "", None, 7):
            s, h, b = self.rig.chat({**chat(), "model": model})
            self.assertEqual((s, json.loads(b)["error"]["type"]), (400, "refused"), model)
            self.assertEqual(h["x-outpost-call-status"], "no_answer")
        self.assertEqual(len(self.rig.fake.requests), 0)
        self.assertEqual(self.last()["reason"], "refused")
        self.assertEqual(self.count(), 5)

    def test_malformed_bodies_are_400_refused(self):
        for raw in (b"not json", b"[1]", b'"s"', b"{}"):
            s, _, b = self.rig.chat(raw=raw)
            self.assertEqual((s, json.loads(b)["error"]["type"]), (400, "refused"), raw)
        s, _, _ = self.rig.chat({"model": "goals", "messages": [{"role": "user", "content": "no system message"}]})
        self.assertEqual(s, 400)
        s, _, _ = self.rig.chat(chat(stream=True))
        self.assertEqual(s, 400)
        self.assertEqual(len(self.rig.fake.requests), 0)

    def test_answer_is_the_providers_body_unchanged_with_the_three_headers(self):
        s, h, b = self.rig.chat(chat(max_tokens=50))
        self.assertEqual(s, 200)
        self.assertEqual(json.loads(b)["choices"][0]["message"]["content"], '{"goals": []}')
        (path, fh, sent), = self.rig.fake.requests
        self.assertEqual(path, "/chat/completions")
        self.assertEqual(fh["Authorization"], f"Bearer {KEY}")
        self.assertNotIn(TOKEN, json.dumps(fh))
        self.assertEqual(sent, {**chat(max_tokens=50), "model": "provider-goals"})
        rec = self.last()
        self.assertEqual(h["x-outpost-request-sha256"], rec["request_sha256"])
        self.assertEqual(h["x-outpost-prompt-sha256"], "sha256:" + hashlib.sha256(SYSTEM.encode()).hexdigest())
        self.assertEqual(h["x-outpost-call-status"], "answer")
        self.assertEqual(rec["response_raw"].encode(), b)

    def test_body_bytes_are_unchanged(self):
        exact = b'{"x":  1,\n "choices": [{"message": {"content": "caf\xc3\xa9"}}]}'
        rig = Rig(respond=lambda *a: (200, exact, {}, 0))
        self.addCleanup(rig.stop)
        s, _, b = rig.chat()
        self.assertEqual((s, b), (200, exact))

    def test_request_hash_is_the_passthrough_audit_key(self):
        _, h, _ = self.rig.chat(chat(max_tokens=9))
        want = canon.request_sha256(segment="language.goals", model="goals", provider_model_id="provider-goals",
                                    prompt_template_version=h["x-outpost-prompt-sha256"], settings={"temperature": 0, "max_tokens": 9},
                                    body={"messages": chat()["messages"]}, image_sha256=None)
        self.assertEqual(h["x-outpost-request-sha256"], want)

    def test_no_answers_by_reason(self):
        want = {"standin:over_budget": (429, "over_budget"), "standin:unavailable": (502, "unavailable"), "standin:echo-key": (502, "unavailable")}
        for text, (status, reason) in want.items():
            before = len(self.rig.fake.requests)
            s, h, b = self.rig.chat(chat(text))
            self.assertEqual((s, json.loads(b)["error"]["type"]), (status, reason), text)
            self.assertEqual(set(json.loads(b)), {"error"})
            self.assertEqual(set(json.loads(b)["error"]), {"type", "message"})
            self.assertEqual(len(self.rig.fake.requests) - before, 1, "no retry")
            self.assertEqual((h["x-outpost-call-status"], self.last()["reason"], self.last()["status"]), ("no_answer", reason, "no_answer"))
            self.assertEqual(self.last()["response_raw"], "")
        self.assertEqual(self.count(), 3)

    def test_connection_refused_is_502_unavailable(self):
        rig = Rig()
        self.addCleanup(rig.stop)
        rig.fake.stop()
        s, _, b = rig.chat()
        self.assertEqual((s, json.loads(b)["error"]["type"]), (502, "unavailable"))

    def test_key_file_unreadable_is_502_and_names_no_key(self):
        rig = Rig(key_mode=0o644)
        self.addCleanup(rig.stop)
        s, _, b = rig.chat()
        self.assertEqual((s, json.loads(b)["error"]["type"]), (502, "unavailable"))
        self.assertNotIn(KEY.encode(), b)
        self.assertEqual(len(rig.fake.requests), 0)


class TestUnrecordable(Base):
    def test_a_lone_surrogate_and_a_nan_are_refused_before_anything_is_sent(self):
        sys_msg = '{"role": "system", "content": "s"}'
        for raw in ('{"model": "goals", "messages": [' + sys_msg + ', {"role": "user", "content": "x\\ud800y"}]}',
                    '{"model": "goals", "temperature": NaN, "messages": [' + sys_msg + ']}',
                    '{"model": "goals", "temperature": Infinity, "messages": [' + sys_msg + ']}',
                    '{"model": "goals", "messages": [{"role": "system", "content": "s\\udfff"}]}'):
            s, _, b = self.rig.chat(raw=raw.encode())
            self.assertEqual((s, json.loads(b)["error"]["type"]), (400, "refused"), raw)
        self.assertEqual((len(self.rig.fake.requests), self.count()), (0, 0))

    def test_settings_outside_the_allowlist_are_refused_never_forwarded_or_recorded(self):
        for extra in ({"fallbacks": ["other-model"]}, {"api_base": "http://127.0.0.1:1"}, {"api_key": "sk-leak-me-1234"}, {"metadata": {"a": 1}},
                      {"models": ["x"]}, {"user_id": "u"}, {"tools": []}):
            s, h, b = self.rig.chat(chat(**extra))
            self.assertEqual((s, json.loads(b)["error"]["type"]), (400, "refused"), extra)
            self.assertNotIn(b"sk-leak", b)
        self.assertEqual((len(self.rig.fake.requests), self.count()), (0, 0))
        self.assertFalse(self.rig.ledger_files()[0].read_bytes().count(b"sk-leak"))

    def test_the_allowlisted_settings_are_forwarded_and_recorded(self):
        extra = {"temperature": 0.2, "max_tokens": 9, "top_p": 0.5, "response_format": {"type": "json_object"}, "seed": 3, "stop": ["x"]}
        s, _, _ = self.rig.chat(chat(**extra))
        self.assertEqual(s, 200)
        self.assertEqual(self.rig.fake.requests[0][2], {**chat(**extra), "model": "provider-goals"})
        self.assertEqual(self.last()["settings"], extra)

    def test_a_served_model_with_a_lone_surrogate_is_recorded_escaped(self):
        rig = Rig(respond=lambda *a: (200, {"model": "gpt\ud800x", "choices": []}, {}, 0))
        self.addCleanup(rig.stop)
        s, _, _ = rig.chat()
        self.assertEqual(s, 200)
        self.assertEqual(rig.proxy.ledger.count, 1)
        self.assertEqual(records(rig.ledger_files()[0])[1][0][2]["served_model"], "gpt\\ud800x")

    def test_a_transport_that_raises_is_a_recorded_no_answer(self):
        with mock.patch.object(server, "post_json", side_effect=RuntimeError("boom " + KEY)):
            s, h, b = self.rig.chat()
        self.assertEqual((s, json.loads(b)["error"]["type"]), (502, "unavailable"))
        self.assertNotIn(KEY.encode(), b)
        self.assertEqual((self.count(), self.last()["reason"]), (1, "unavailable"))


def http_client_get(port):
    import http.client
    c = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
    c.request("GET", "/healthz")
    c.getresponse().read()


class TestLoad(unittest.TestCase):
    def test_concurrent_calls_all_answer_and_all_record(self):
        rig = Rig(respond=lambda *a: (200, {"choices": [{"message": {"content": "ok"}}]}, {}, 0.3))
        self.addCleanup(rig.stop)
        out = []
        threads = [threading.Thread(target=lambda i=i: out.append(rig.chat(chat(f"call {i}"))[0])) for i in range(8)]
        t0 = time.monotonic()
        for t in threads:
            t.start()
        for t in threads:
            t.join()
        self.assertEqual(out, [200] * 8)
        self.assertLess(time.monotonic() - t0, 2.0, "the calls ran side by side")
        recs = records(rig.ledger_files()[0])[1]
        self.assertEqual(sorted(r[2]["request"]["messages"][1]["content"] for r in recs), sorted(f"call {i}" for i in range(8)))

    def test_a_stalled_client_is_dropped_before_and_after_authorization(self):
        with mock.patch.object(server, "REQUEST_TIMEOUT_S", 1):
            rig = Rig()
        self.addCleanup(rig.stop)
        t0 = time.monotonic()
        for head in (b"", b"POST /v1/chat/completions HTTP/1.0\r\nAuthorization: Bearer " + TOKEN.encode() + b"\r\nContent-Length: 500\r\n\r\n{"):
            with socket.create_connection(("127.0.0.1", rig.port), timeout=10) as c:
                c.sendall(head)
                c.settimeout(10)
                try:
                    got = c.recv(4096)
                except OSError:
                    got = b""
                self.assertEqual(got, b"")      # closed by the proxy, not answered
        self.assertLess(time.monotonic() - t0, 6)
        self.assertEqual((len(rig.fake.requests), rig.proxy.ledger.count), (0, 0))
        self.assertEqual(rig.chat()[0], 200)       # and the proxy still serves

    def test_over_the_concurrency_cap_is_503(self):
        rig = Rig(respond=lambda *a: (200, {"choices": []}, {}, 1.5), max_concurrent=1)
        self.addCleanup(rig.stop)
        first = []
        t = threading.Thread(target=lambda: first.append(rig.chat()[0]))
        t.start()
        time.sleep(0.4)
        with socket.create_connection(("127.0.0.1", rig.port), timeout=10) as c:      # sends nothing: the 503 is written without reading
            got = b""
            while chunk := c.recv(4096):
                got += chunk
        t.join()
        head, _, body = got.partition(b"\r\n\r\n")
        self.assertTrue(head.startswith(b"HTTP/1.0 503"), got)
        self.assertEqual((json.loads(body)["error"]["type"], first), ("unavailable", [200]))
        self.assertEqual(rig.proxy.ledger.count, 1)

    def test_a_byte_drip_client_is_cut_at_the_overall_deadline_and_the_proxy_keeps_serving(self):
        for name, value in (("REQUEST_TIMEOUT_S", 5), ("REQUEST_DEADLINE_S", 1.5)):
            patch = mock.patch.object(server, name, value)
            patch.start()
            self.addCleanup(patch.stop)
        rig = Rig(max_concurrent=2)
        self.addCleanup(rig.stop)
        head = b"POST /v1/chat/completions HTTP/1.0\r\nAuthorization: Bearer " + TOKEN.encode() + b"\r\nContent-Length: 400\r\n\r\n"
        conns, t0 = [], time.monotonic()
        for _ in range(2):      # as many drips as the cap has slots
            c = socket.create_connection(("127.0.0.1", rig.port), timeout=10)
            c.sendall(head)
            conns.append(c)
        closed_at = [None, None]
        while time.monotonic() - t0 < 6 and None in closed_at:
            for i, c in enumerate(conns):
                if closed_at[i] is None:
                    try:
                        c.sendall(b"{")
                        if c.recv(1, socket.MSG_DONTWAIT) == b"":
                            closed_at[i] = time.monotonic() - t0
                    except BlockingIOError:
                        pass
                    except OSError:
                        closed_at[i] = time.monotonic() - t0
            time.sleep(0.3)      # a byte each 0.3 s: never 5 s of silence
        for c in conns:
            c.close()
        self.assertNotIn(None, closed_at, "the drip was never cut")
        self.assertLess(max(closed_at), 4)
        self.assertEqual(rig.chat()[0], 200)       # the slots are free again
        self.assertEqual(rig.proxy.ledger.count, 1)

    def test_a_request_still_being_read_at_shutdown_is_not_forwarded(self):
        rig = Rig()
        self.addCleanup(rig.stop)
        body = json.dumps(chat()).encode()
        with socket.create_connection(("127.0.0.1", rig.port), timeout=10) as c:
            c.sendall(b"POST /v1/chat/completions HTTP/1.0\r\nAuthorization: Bearer " + TOKEN.encode() + b"\r\nContent-Length: "
                      + str(len(body)).encode() + b"\r\n\r\n" + body[:20])
            time.sleep(0.3)
            rig.proxy.begin_shutdown()
            self.assertTrue(rig.proxy.drain(1))
            rig.proxy.ledger.close()
            c.sendall(body[20:])
            got = b""
            while chunk := c.recv(4096):
                got += chunk
        self.assertTrue(got.startswith(b"HTTP/1.0 503"), got)
        self.assertEqual(len(rig.fake.requests), 0)

    def test_a_slot_is_not_leaked_when_the_thread_does_not_start(self):
        rig = Rig(max_concurrent=1)
        self.addCleanup(rig.stop)
        with mock.patch.object(threading.Thread, "start", side_effect=RuntimeError("no thread")):
            with self.assertRaises(OSError):
                http_client_get(rig.port)
        self.assertEqual(rig.chat()[0], 200)       # a leaked slot would answer 503

    def test_short_token_files_are_refused(self):
        rig = Rig()
        self.addCleanup(rig.stop)
        (rig.dir / "token").unlink()
        from rig import secret
        secret(rig.dir / "token", "short-token")
        c = cfg.parse({**json.loads((rig.dir / "config.json").read_text())}) if (rig.dir / "config.json").exists() else rig.config
        self.assertEqual(cli.serve(c), 2)


class TestTimeout(unittest.TestCase):
    def test_provider_timeout_is_504_before_the_client_gives_up(self):
        rig = Rig(provider_timeout_s=1.0, client_timeout_s=3.0, respond=lambda *a: (200, {"choices": []}, {}, 2.5))
        self.addCleanup(rig.stop)
        t0 = time.monotonic()
        s, h, b = rig.chat()
        took = time.monotonic() - t0
        self.assertEqual((s, json.loads(b)["error"]["type"]), (504, "timeout"))
        self.assertLess(took, rig.config.client_timeout_s)
        self.assertEqual(h["x-outpost-call-status"], "no_answer")
        self.assertEqual(len(rig.fake.requests), 1, "no retry")
        rec = records(rig.ledger_files()[0])[1][-1][2]
        self.assertEqual((rec["reason"], rec["response_raw"]), ("timeout", ""))
        self.assertGreaterEqual(rec["latency_ms"], 900)

    def test_provider_timeout_must_sit_below_the_clients(self):
        base = {"base_url": "http://127.0.0.1:1", "alias": "goals", "key_file": "/k", "token_file": "/t", "ledger_dir": "/l", "client_timeout_s": 10}
        cfg.parse({**base, "provider_timeout_s": 9})
        for bad in (10, 9.5, 20):
            with self.assertRaises(cfg.ConfigError):
                cfg.parse({**base, "provider_timeout_s": bad})


class TestRedaction(Base):
    def test_a_provider_error_that_echoes_the_key_leaves_no_trace(self):
        s, h, b = self.rig.chat(chat("standin:echo-key"))
        self.assertEqual(s, 502)
        for secret in (KEY, KEY[-4:], TOKEN, "sk-"):
            self.assertNotIn(secret.encode(), b, secret)
        self.assertIn("[redacted]", json.loads(b)["error"]["message"])
        self.assertNotIn(KEY.encode(), json.dumps(h).encode())
        for f in self.rig.ledger_files():
            data = f.read_bytes()
            for secret in (KEY, KEY[-4:], TOKEN, "Bearer", "Authorization"):
                self.assertNotIn(secret.encode(), data, secret)

    def test_an_answer_that_echoes_the_key_is_redacted_in_the_ledger_only(self):
        rig = Rig(respond=lambda p, h, body: (200, {"choices": [{"message": {"content": f"your key is {KEY} and Bearer {TOKEN}"}}]}, {}, 0))
        self.addCleanup(rig.stop)
        s, _, b = rig.chat()
        self.assertEqual(s, 200)
        self.assertIn(KEY.encode(), b)      # the provider's body is passed through unchanged
        data = rig.ledger_files()[0].read_bytes()
        self.assertNotIn(KEY.encode(), data)
        self.assertNotIn(TOKEN.encode(), data)

    def test_the_key_and_the_token_never_reach_the_ledger_of_an_ordinary_call(self):
        self.rig.chat()
        data = self.rig.ledger_files()[0].read_bytes()
        for secret in (KEY, TOKEN, "Bearer"):
            self.assertNotIn(secret.encode(), data)


class TestLedger(Base):
    def test_metadata_topic_and_record(self):
        s, _, body = self.rig.chat(chat(max_tokens=20))
        self.assertEqual(s, 200)
        self.rig.chat(chat("standin:over_budget"))
        meta, recs = records(self.rig.ledger_files()[0])
        m = meta["outpost.recording"]
        self.assertEqual({k: m[k] for k in ("sensor", "kind", "reader.program", "reader.version")},
                         {"sensor": "modelgate", "kind": "record", "reader.program": "modelgate", "reader.version": __version__})
        self.assertTrue(m["started_at_ns"].isdigit() and abs(int(m["started_at_ns"]) - time.time_ns()) < 60 * 10**9)
        self.assertEqual([r[0] for r in recs], ["/modelgate/calls"] * 2)
        topic, log_time, rec, raw = recs[0]
        self.assertEqual(sensors.channel(topic).schema, "outpost.ModelCall")
        self.assertEqual({k: rec[k] for k in ("segment", "model", "provider_model_id", "mode", "status", "reason", "parser_version", "answer", "contract_version",
                                              "image_sha256", "response_truncated", "tokens_in", "tokens_out", "cost_usd", "served_model")},
                         {"segment": "language.goals", "model": "goals", "provider_model_id": "provider-goals", "mode": "live", "status": "answer",
                          "reason": None, "parser_version": "passthrough", "answer": None, "contract_version": 1, "image_sha256": None,
                          "response_truncated": False, "tokens_in": 120, "tokens_out": 8, "cost_usd": 0.0004, "served_model": "standin-model"})
        self.assertEqual(rec["settings"], {"temperature": 0, "max_tokens": 20})
        self.assertEqual(rec["request"], {"messages": chat()["messages"], "settings": {"temperature": 0, "max_tokens": 20}})
        self.assertEqual(rec["response_raw"], body.decode())
        self.assertEqual(rec["prompt_template_version"], "sha256:" + hashlib.sha256(SYSTEM.encode()).hexdigest())
        self.assertEqual(log_time, rec["started_at_ns"] + rec["latency_ms"] * 10**6)
        self.assertEqual(set(rec), set(modelcallmsg.decode_record(modelcallmsg.encode(rec))))
        self.assertEqual(recs[1][2]["reason"], "over_budget")

    def test_one_file_for_each_start(self):
        folder = self.rig.dir
        self.rig.chat()
        second = Rig(folder=folder)
        self.addCleanup(second.stop)
        second.chat()
        files = second.ledger_files()
        self.assertEqual(len(files), 2)
        self.assertEqual([len(records(f)[1]) for f in files], [1, 1])
        self.assertEqual(oct(os.stat(files[0]).st_mode & 0o777), oct(0o600))

    def test_a_response_over_the_cap_is_cut_and_marked(self):
        big = {"choices": [{"message": {"content": "x" * (70 * 1024)}}]}
        rig = Rig(respond=lambda *a: (200, big, {}, 0))
        self.addCleanup(rig.stop)
        s, _, b = rig.chat()
        self.assertEqual(s, 200)
        self.assertGreater(len(b), 70 * 1024)
        rec = records(rig.ledger_files()[0])[1][0][2]
        self.assertTrue(rec["response_truncated"])
        self.assertEqual(len(rec["response_raw"].encode()), 64 * 1024)

    def test_part_follower_reads_a_half_written_ledger_and_part_entry_accepts_it(self):
        for text in ("one", "two", "standin:unavailable"):
            self.rig.chat(chat(text))
        path = self.rig.ledger_files()[0]
        pf = mcapio.PartFollower(path)
        got = pf.poll()        # the proxy is running: no footer yet
        self.assertEqual([g[0] for g in got], ["/modelgate/calls"] * 3)
        self.assertEqual([modelcallmsg.decode_record(g[4])["reason"] for g in got], [None, None, "unavailable"])
        self.assertEqual(pf.take_errors(), [])
        entry = sensors.part_entry(path, pf.meta, set())
        self.assertEqual((entry["program"], entry["sensor"], entry["version"]), ("modelgate", "modelgate", __version__))
        self.rig.chat(chat("four"))
        self.assertEqual(len(pf.poll()), 1)       # followed: the next record arrives
        self.rig.proxy.ledger.close()
        self.assertEqual(len(mcapio.PartFollower(path).poll()), 4)     # and the finished file reads the same


class TestConfig(unittest.TestCase):
    BASE = {"base_url": "http://127.0.0.1:4000/v1", "alias": "goals", "key_file": "/run/secrets/k", "token_file": "/run/secrets/t",
            "ledger_dir": "/var/lib/modelgate", "client_timeout_s": 60}

    def test_defaults_and_refusals(self):
        c = cfg.parse(self.BASE)
        self.assertEqual((c.listen_port, c.provider_timeout_s, c.provider_model_id), (4010, 25.0, "goals"))
        self.assertEqual(c.listen_host, "127.0.0.1")
        for bad in ({"api_key": "sk-x"}, {"key": "sk-x"}, {"token": "t"}, {"key_file": "relative"}, {"base_url": "http://api.openai.com"},
                    {"listen_port": "4010"}, {"alias": ""}, {"client_timeout_s": 0}):
            with self.assertRaises(cfg.ConfigError, msg=bad):
                cfg.parse({**self.BASE, **bad})
        for k in cfg.REQUIRED:
            with self.assertRaises(cfg.ConfigError, msg=k):
                cfg.parse({a: b for a, b in self.BASE.items() if a != k})


class TestStandin(unittest.TestCase):
    def start(self, folder, port):
        return subprocess.Popen([sys.executable, "-m", "outpost_modelgate_serve.standin", "--dir", str(folder), "--port", str(port)],
                                stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)

    def test_a_term_during_a_slow_call_still_records_it(self):
        import http.client
        with socket.socket() as s:
            s.bind(("127.0.0.1", 0))
            port = s.getsockname()[1]
        folder = Path(tempfile.mkdtemp(prefix="standin-"))
        p = self.start(folder, port)
        got = []
        try:
            for _ in range(100):
                try:
                    c = http.client.HTTPConnection("127.0.0.1", port, timeout=2)
                    c.request("GET", "/healthz")
                    c.getresponse().read()
                    break
                except OSError:
                    time.sleep(0.1)
            token = (folder / "token").read_text().strip()

            def slow():
                c = http.client.HTTPConnection("127.0.0.1", port, timeout=30)
                c.request("POST", "/v1/chat/completions", json.dumps(chat("standin:slow")), {"Authorization": f"Bearer {token}"})
                got.append(c.getresponse().status)

            t = threading.Thread(target=slow)
            t.start()
            time.sleep(0.8)
            p.send_signal(signal.SIGTERM)
            t.join(20)
        finally:
            try:
                out, _ = p.communicate(timeout=30)
            except subprocess.TimeoutExpired:
                p.kill()
                out, _ = p.communicate()
        self.assertEqual((got, p.returncode), ([200], 0), out)
        (ledger,) = (folder / "ledger").glob("*.mcap")
        self.assertEqual(len(records(ledger)[1]), 1)
        self.assertTrue(ledger.read_bytes().endswith(b"\x89MCAP0\r\n"), "the file was finished")

    def test_the_documented_command_serves_and_stops(self):
        with socket.socket() as s:
            s.bind(("127.0.0.1", 0))
            port = s.getsockname()[1]
        folder = Path(tempfile.mkdtemp(prefix="standin-"))
        p = subprocess.Popen([sys.executable, "-m", "outpost_modelgate_serve.standin", "--dir", str(folder), "--port", str(port)],
                             stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
        try:
            import http.client
            for _ in range(100):
                try:
                    c = http.client.HTTPConnection("127.0.0.1", port, timeout=2)
                    c.request("GET", "/healthz")
                    self.assertEqual(c.getresponse().status, 200)
                    break
                except OSError:
                    time.sleep(0.1)
            else:
                self.fail("the stand-in did not come up")
            token = (folder / "token").read_text().strip()
            for text, status in (("hello", 200), ("standin:over_budget", 429), ("standin:unavailable", 502)):
                c = http.client.HTTPConnection("127.0.0.1", port, timeout=20)
                c.request("POST", "/v1/chat/completions", json.dumps(chat(text)), {"Authorization": f"Bearer {token}"})
                self.assertEqual(c.getresponse().status, status, text)
            c = http.client.HTTPConnection("127.0.0.1", port, timeout=20)
            c.request("POST", "/v1/chat/completions", json.dumps(chat("standin:timeout")), {"Authorization": f"Bearer {token}"})
            self.assertEqual(c.getresponse().status, 504)
        finally:
            p.send_signal(signal.SIGTERM)
            out, _ = p.communicate(timeout=20)
        self.assertEqual(p.returncode, 0, out)
        (ledger,) = (folder / "ledger").glob("*.mcap")
        self.assertEqual(len(records(ledger)[1]), 4)
        self.assertFalse(re.search(r"sk-standin", out), "the key is never printed")
        self.assertNotIn((folder / "key").read_text().strip(), out)


if __name__ == "__main__":
    unittest.main()
