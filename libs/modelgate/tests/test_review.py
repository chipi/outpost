"""Tests for the independent review's findings on 25e2c46f, numbered as the review numbered them."""

import json
import os
import pathlib
import tempfile
import time
import unittest
from unittest import mock

from outpost_modelgate import Gateway, ModelEntry, Registry, check_answer, redact, transport
from outpost_modelgate.adapters import ADAPTERS
from outpost_modelgate.keyfile import KeyFileError, read_key_file

import fakes
from fakes import BUDGET_429, KEY, Drip, FakeProvider, chat, reply

POINTS = '[{"label": "cube", "point": [412.5, 233]}]'


class Base(unittest.TestCase):
    def serve(self, fn, **reg):
        p = FakeProvider(fn)
        self.addCleanup(p.close)
        self.provider = p
        return Gateway(fakes.registry(p.url, **reg))

    def no_answer(self, gw, req=None, key=KEY, reason=None):
        doc, rec = gw.call(req or fakes.vision(), key=key)
        self.assertEqual(doc["status"], "no_answer", doc)
        self.assertIsNone(check_answer(doc))
        if reason:
            self.assertEqual(doc["reason"], reason, doc)
        return doc, rec


class NeverRaises(Base):
    """1. Gateway.call gives a no-answer for every input the review reproduced."""

    def test_a_lone_surrogate_in_the_request(self):
        for req in (fakes.vision(labels=("cu\ud800be",)), fakes.vision(ident="a\udfffb")):
            self.no_answer(self.serve(lambda *a: reply(payload=chat(POINTS))), req, reason="refused")

    def test_a_huge_integer_in_the_request_or_in_the_reply(self):
        req = fakes.vision()
        req["query"]["max_items"] = 10 ** 400
        self.no_answer(self.serve(lambda *a: reply(payload=chat(POINTS))), req, reason="refused")
        big = "1" + "0" * 400
        gw = self.serve(lambda *a: reply(payload=chat('[{"label": "c", "point": [' + big + ', 2]}]')))
        self.no_answer(gw, reason="parse_failure")
        gw = self.serve(lambda *a: reply(payload=chat('[{"label": "c", "point": [1, 2], "confidence": ' + big + '}]')))
        self.assertEqual(gw.call(fakes.vision(), key=KEY)[0]["items"][0]["confidence"], None)

    def test_a_reply_whose_message_is_a_string_or_null(self):
        for msg in ("hello", None, 5, ["x"]):
            gw = self.serve(lambda *a, m=msg: reply(payload={"choices": [{"message": m}]}))
            self.no_answer(gw, reason="parse_failure")
        gw = self.serve(lambda *a: reply(payload={"choices": ["x"]}))
        self.no_answer(gw, reason="parse_failure")

    def test_deeply_nested_model_text_and_request(self):
        gw = self.serve(lambda *a: reply(payload=chat("[" * 200000)))
        self.no_answer(gw, reason="parse_failure")
        req = fakes.vision()
        deep = []
        for _ in range(2000):
            deep = [deep]
        req["query"]["labels"] = deep
        self.no_answer(gw, req, reason="refused")

    def test_an_unknown_adapter_is_refused_at_registration_and_still_safe_if_it_gets_through(self):
        with self.assertRaises(ValueError):
            ModelEntry("m", "p", "nope", "http://127.0.0.1:1", ("vision.point",))
        gw = self.serve(lambda *a: reply(payload=chat(POINTS)))
        object.__setattr__(gw.registry.entries["lite"], "adapter", "nope")
        self.no_answer(gw)

    def test_an_unplanned_error_gives_a_fixed_detail_with_no_exception_text(self):
        boom = RuntimeError(f"secret {KEY}")
        gw = self.serve(lambda *a: reply(payload=chat(POINTS)))
        with mock.patch.object(ADAPTERS["openai"], "parse", side_effect=boom):
            doc, rec = self.no_answer(gw, reason="parse_failure")
        self.assertNotIn(KEY, json.dumps([doc, rec]))
        with mock.patch.object(ADAPTERS["openai"], "wire", side_effect=boom):
            doc, rec = self.no_answer(gw, reason="unavailable")
        self.assertNotIn(KEY, json.dumps([doc, rec]))
        with mock.patch("outpost_modelgate.contract.validate_request", side_effect=boom):
            doc, rec = self.no_answer(gw, reason="refused")
        self.assertNotIn(KEY, json.dumps([doc, rec]))
        with mock.patch.object(Gateway, "_replay", side_effect=boom):
            doc, _ = gw.call(fakes.vision(mode="replay"))
        self.assertEqual(doc["reason"], "unavailable")


class Deadline(Base):
    """2. The timeout is for the whole reply."""

    def test_a_slow_drip_times_out_at_the_deadline(self):
        gw = self.serve(lambda *a: reply(payload=Drip(promised=1000, sent=20, gap=0.3)), timeout_s={"vision": 0.6})
        t0 = time.monotonic()
        doc, _ = self.no_answer(gw, reason="timeout")
        self.assertLess(time.monotonic() - t0, 2.5)

    def test_a_drip_of_the_headers_times_out_too(self):
        gw = self.serve(lambda *a: reply(payload=chat(POINTS), delay=3), timeout_s={"vision": 0.4})
        t0 = time.monotonic()
        self.no_answer(gw, reason="timeout")
        self.assertLess(time.monotonic() - t0, 2)


class KeyCoversFrameSize(Base):
    """3."""

    def test_the_same_pixels_at_another_declared_size_are_another_call(self):
        gw = self.serve(lambda *a: reply(payload=chat(POINTS)))
        a = gw.call(fakes.vision(), key=KEY)[0]["call"]["request_sha256"]
        b = gw.call(fakes.vision(width=320, height=240), key=KEY)[0]["call"]["request_sha256"]
        self.assertNotEqual(a, b)
        self.assertEqual(a, gw.call(fakes.vision(ident="other", at=7), key=KEY)[0]["call"]["request_sha256"])


class RawEnvelope(Base):
    """5. The record keeps the provider's whole reply on a parse_failure."""

    def test_parse_failure_keeps_the_envelope(self):
        payload = chat("no json at all", cost=0.5)
        gw = self.serve(lambda *a: reply(payload=payload))
        _, rec = self.no_answer(gw, reason="parse_failure")
        self.assertEqual(rec["response_raw"], json.dumps(payload))
        gw = self.serve(lambda *a: reply(payload=b"<html>not a completion</html>"))
        _, rec = self.no_answer(gw, reason="parse_failure")
        self.assertEqual(rec["response_raw"], "<html>not a completion</html>")


class RedactionKeepsWords(unittest.TestCase):
    """6."""

    def test_benign_text_survives(self):
        text = "a desk-lamp, a risk-averse bearer of news, Bearer of bad tidings, boxes wxyz and 5678 at ask-me"
        self.assertEqual(redact(text, (KEY,)), text)

    def test_tokens_and_masked_forms_go(self):
        out = redact(f"Bearer abcdefgh12 sk-proj-AbCd123 sk-...ab12 ...{KEY[-4:]} {KEY}", (KEY,))
        for bad in ("abcdefgh12", "AbCd123", "ab12", KEY, "..." + KEY[-4:]):
            self.assertNotIn(bad, out)

    def test_the_budget_body_loses_its_masked_key(self):
        out = redact(BUDGET_429["error"]["message"], ("sk-realkeyvalue-ab12",))
        self.assertNotIn("ab12", out)
        self.assertIn("Budget has been exceeded", out)


class RedactBeforeCut(Base):
    def test_a_key_across_the_excerpt_boundary_leaves_no_fragment(self):
        key = "AIzaFakeCanaryKey0987654321"
        gw = self.serve(lambda *a: reply(500, ("x " * 95 + key).encode()))
        doc, rec = self.no_answer(gw, key=key, reason="unavailable")
        self.assertNotIn("AIzaFak", json.dumps([doc, rec]))


class BaseUrl(unittest.TestCase):
    """8."""

    def entry(self, url):
        return ModelEntry("m", "p", "openai", url, ("vision.point",))

    def test_allowed(self):
        for url in ("https://litellm.example.com/v1", "https://8.8.8.8", "http://127.0.0.1:4001", "http://localhost:1",
                    "http://homelab:4001", "http://192.168.1.5", "http://10.0.0.2", "http://100.101.102.103:4001",
                    "http://[::1]:80", "http://svc-1.tail1234.ts.net:4001"):
            with self.subTest(url):
                self.entry(url)

    def test_refused(self):
        for url in ("http://8.8.8.8", "http://example.com", "ftp://homelab", "file:///etc/passwd", "homelab:4001", "", "https://"):
            with self.subTest(url), self.assertRaises(ValueError):
                self.entry(url)


class KeyFileHardening(unittest.TestCase):
    def setUp(self):
        self.d = tempfile.TemporaryDirectory()
        self.addCleanup(self.d.cleanup)
        self.path = os.path.join(self.d.name, "key")
        with open(self.path, "w") as f:
            f.write("abc123\n")
        os.chmod(self.path, 0o600)

    def test_a_symlink_is_refused_even_to_a_good_file(self):
        link = os.path.join(self.d.name, "link")
        os.symlink(self.path, link)
        with self.assertRaises(KeyFileError):
            read_key_file(link)

    def test_a_file_of_another_owner_is_refused(self):
        with mock.patch("os.geteuid", return_value=os.geteuid() + 1), self.assertRaisesRegex(KeyFileError, "owned"):
            read_key_file(self.path)

    def test_a_loose_mode_is_refused_and_a_strict_one_read(self):
        os.chmod(self.path, 0o400)
        self.assertEqual(read_key_file(self.path), "abc123")
        os.chmod(self.path, 0o620)
        with self.assertRaises(KeyFileError):
            read_key_file(self.path)


class Labels(Base):
    """10 and 11."""

    def test_labels_are_stripped_and_a_blank_one_is_refused(self):
        gw = self.serve(lambda *a: reply(payload=chat(POINTS)))
        doc, rec = gw.call(fakes.vision(labels=("  cube ",)), key=KEY)
        self.assertEqual(rec["request"]["query"]["labels"], ["cube"])
        self.assertEqual(doc["call"]["request_sha256"], gw.call(fakes.vision(), key=KEY)[0]["call"]["request_sha256"])
        for labels in (("   ",), ("cube", "\t")):
            self.no_answer(gw, fakes.vision(labels=labels), reason="refused")

    def test_a_model_label_of_spaces_is_a_parse_failure(self):
        gw = self.serve(lambda *a: reply(payload=chat('[{"label": "  ", "point": [1, 2]}]')))
        self.no_answer(gw, reason="parse_failure")

    def test_empty_frame_data_is_refused(self):
        gw = self.serve(lambda *a: reply(payload=chat(POINTS)))
        req = fakes.vision()
        req["frame"]["data"] = ""
        self.no_answer(gw, req, reason="refused")
        self.assertEqual(self.provider.requests, [])


class CheckAnswerStrictness(unittest.TestCase):
    """12."""

    def call(self, **over):
        c = {"contract_version": 1, "mode": "live", "status": "answer", "reason": None, "request_sha256": "a" * 64,
             "image_sha256": None, "latency_ms": 1, "tokens_in": None, "tokens_out": None, "started_at_ns": 1}
        c.update(over)
        return c

    def answer(self, items, call=None):
        return {"contract_version": 1, "status": "answer", "segment": "vision.point", "frame_id": "f", "captured_at_ns": 1,
                "model": "m", "items": items, "call": call or self.call()}

    def test_hex_is_checked(self):
        item = [{"label": "c", "x": 1, "y": 2, "confidence": None}]
        self.assertIsNone(check_answer(self.answer(item)))
        self.assertIsNotNone(check_answer(self.answer(item, self.call(request_sha256="Z" * 64))))
        self.assertIsNotNone(check_answer(self.answer(item, self.call(image_sha256="G" * 64))))

    def test_no_answer_fields_are_typed(self):
        base = {"contract_version": 1, "status": "no_answer", "segment": "s", "reason": "timeout", "detail": "d",
                "frame_id": "f", "captured_at_ns": 1, "call": self.call(status="no_answer", reason="timeout")}
        self.assertIsNone(check_answer(base))
        for k, v in {"segment": 5, "frame_id": 5, "captured_at_ns": "1", "detail": None}.items():
            with self.subTest(k):
                self.assertIsNotNone(check_answer({**base, k: v}))

    def test_coordinates_are_checked_against_the_frame(self):
        item = [{"label": "c", "x": 700, "y": 2, "confidence": None}]
        self.assertIsNone(check_answer(self.answer(item)))
        self.assertIsNotNone(check_answer(self.answer(item), {"width": 640, "height": 480}))


class MetaAndRecord(Base):
    """13, and the record's cost_usd and served_model."""

    H = {"x-litellm-key-spend": "5.2", "x-litellm-key-max-budget": "5", "x-litellm-model-name": "openrouter/qwen"}

    def test_the_budget_reply_is_over_budget_and_a_plain_429_is_not(self):
        gw = self.serve(lambda *a: reply(429, BUDGET_429, self.H))
        meta = {}
        doc, rec = gw.call(fakes.vision(), key=KEY, meta=meta)
        self.assertEqual(doc["reason"], "over_budget")
        self.assertEqual(meta, {"key_spend_usd": 5.2, "key_max_budget_usd": 5.0, "served_model": "openrouter/qwen"})
        self.assertEqual(rec["served_model"], "openrouter/qwen")
        self.assertNotIn("ab12", json.dumps([doc, rec]))
        gw = self.serve(lambda *a: reply(429, {"error": {"message": "rate limited", "type": "rate_limit"}}))
        self.assertEqual(gw.call(fakes.vision(), key=KEY)[0]["reason"], "unavailable")

    def test_the_record_carries_cost_and_served_model(self):
        gw = self.serve(lambda *a: reply(payload=chat(POINTS, cost=6.78e-05), headers=self.H))
        _, rec = gw.call(fakes.vision(), key=KEY)
        self.assertEqual((rec["cost_usd"], rec["served_model"]), (6.78e-05, "openrouter/qwen"))
        gw = self.serve(lambda *a: reply(payload=chat(POINTS), headers={"x-litellm-response-cost": "0.001"}))
        self.assertEqual(gw.call(fakes.vision(), key=KEY)[1]["cost_usd"], 0.001)
        _, rec = gw.call(fakes.vision(origin="real"), key=KEY)
        self.assertEqual((rec["cost_usd"], rec["served_model"]), (None, None))


class Transport(Base):
    def test_an_http_proxy_variable_is_ignored(self):
        proxy = FakeProvider(lambda *a: reply(payload=chat("[]")))
        self.addCleanup(proxy.close)
        gw = self.serve(lambda *a: reply(payload=chat(POINTS)))
        env = {k: proxy.url for k in ("HTTP_PROXY", "http_proxy", "ALL_PROXY")}
        with mock.patch.dict(os.environ, env):
            self.assertEqual(gw.call(fakes.vision(), key=KEY)[0]["status"], "answer")
        self.assertEqual((len(self.provider.requests), len(proxy.requests)), (1, 0))

    def test_a_body_over_the_limit_is_unavailable(self):
        gw = self.serve(lambda *a: reply(payload=b"x" * 5000))
        with mock.patch.object(transport, "MAX_RESPONSE_BYTES", 1000):
            doc, _ = self.no_answer(gw, reason="unavailable")
        self.assertIn("larger than 1000 bytes", doc["detail"])


if __name__ == "__main__":
    unittest.main()
