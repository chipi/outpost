import copy
import socket
import unittest
from unittest import mock

from outpost_modelgate import CacheError, Gateway, SealedCache, canonical_json, request_sha256
from outpost_modelgate.canon import sha256_hex

import fakes
from fakes import KEY, FakeProvider, chat, reply

POINTS = '[{"label": "cube", "point": [412.5, 233]}]'
STEPS = '{"steps": [{"verb": "grip_close"}]}'


def minimal_record(**over):
    sha = request_sha256(segment="vision.point", model="lite", provider_model_id="robot-vlm", prompt_template_version="p1",
                         settings={}, body={"query": {"labels": ["cube"], "max_items": 10}}, image_sha256="a" * 64)
    r = {"contract_version": 1, "mode": "live", "status": "answer", "reason": None, "request_sha256": sha,
         "image_sha256": "a" * 64, "latency_ms": 7, "tokens_in": 1, "tokens_out": 2, "started_at_ns": 3,
         "segment": "vision.point", "model": "lite", "provider_model_id": "robot-vlm", "settings": {},
         "prompt_template_version": "p1", "parser_version": "v1",
         "request": {"query": {"labels": ["cube"], "max_items": 10}}, "response_raw": "", "response_truncated": False,
         "answer": {"items": [{"label": "cube", "x": 1, "y": 2, "confidence": None}]}}
    r.update(over)
    return r


class SealedCacheTests(unittest.TestCase):
    def test_identity_is_a_fixed_hash_over_the_sorted_records(self):
        r = minimal_record()
        cache = SealedCache([r])
        self.assertEqual(cache.sha256, sha256_hex(canonical_json([r])))
        # from `printf '%s' <the canonical text of [r]> | sha256sum`, with the record's key from the fixed-hash rules
        self.assertEqual(r["request_sha256"], "097a18fc8c102f4235c92765328f70542f5d84b5ecec73f06856a51968ec3463")
        self.assertEqual(cache.sha256, "5649b190abdb689c6424a069982c37ef63d5013289a53461cef7305072c87738")
        self.assertEqual(cache.short, cache.sha256[:8])

    def test_order_does_not_matter_and_a_change_does(self):
        a = minimal_record()
        b = minimal_record(image_sha256="b" * 64)
        b["request_sha256"] = request_sha256(segment="vision.point", model="lite", provider_model_id="robot-vlm",
                                             prompt_template_version="p1", settings={},
                                             body={"query": {"labels": ["cube"], "max_items": 10}}, image_sha256="b" * 64)
        self.assertEqual(SealedCache([a, b]).sha256, SealedCache([b, a]).sha256)
        c = copy.deepcopy(a)
        c["answer"]["items"][0]["x"] = 99
        self.assertNotEqual(SealedCache([c]).sha256, SealedCache([a]).sha256)

    def test_a_mismatched_identity_is_refused(self):
        r = minimal_record()
        good = SealedCache([r]).sha256
        SealedCache([r], expected_sha256=good)
        r["answer"]["items"][0]["x"] = 99
        with self.assertRaisesRegex(CacheError, "identity"):
            SealedCache([r], expected_sha256=good)

    def test_records_that_are_not_sealable(self):
        r = minimal_record()
        cases = {"no answer": {"status": "no_answer", "reason": "timeout"}, "replay record": {"mode": "replay"},
                 "key does not recompute": {"settings": {"temperature": 1}}}
        for name, over in cases.items():
            with self.subTest(name), self.assertRaises(CacheError):
                SealedCache([minimal_record(**over)])
        with self.assertRaisesRegex(CacheError, "two records"):
            SealedCache([r, copy.deepcopy(r)])


class ReplayTests(unittest.TestCase):
    def setUp(self):
        self.provider = FakeProvider(lambda path, h, body: reply(payload=chat(
            STEPS if "pick-and-place" in body["messages"][0]["content"][0]["text"] else POINTS)))
        gw = Gateway(fakes.registry(self.provider.url))
        self.live = [gw.call(fakes.vision(), key=KEY), gw.call(fakes.planning(), key=KEY)]
        self.assertEqual([d["status"] for d, _ in self.live], ["answer", "answer"])
        self.provider.close()
        self.cache = SealedCache([r for _, r in self.live])
        self.gw = Gateway(fakes.registry(self.provider.url), cache=self.cache)

    def replay(self, req):
        req = copy.deepcopy(req)
        req["mode"] = "replay"
        return self.gw.call(req)

    def test_a_replay_answers_from_the_cache_with_no_network_and_no_key(self):
        def no_socket(*a, **k):
            raise AssertionError("a socket was opened during replay")
        with mock.patch.object(socket, "socket", no_socket), mock.patch.object(socket, "create_connection", no_socket), \
                mock.patch.object(socket, "getaddrinfo", no_socket):
            doc, rec = self.replay(fakes.vision())
            pdoc, _ = self.replay(fakes.planning())
            miss, _ = self.replay(fakes.vision(labels=("ball",)))
        live_doc = self.live[0][0]
        self.assertEqual(doc["status"], "answer")
        self.assertEqual(doc["items"], live_doc["items"])
        self.assertEqual(pdoc["proposal"], self.live[1][0]["proposal"])
        self.assertEqual((doc["call"]["mode"], doc["call"]["tokens_in"]), ("replay", None))
        self.assertEqual(doc["call"]["request_sha256"], live_doc["call"]["request_sha256"])
        self.assertEqual((miss["reason"], miss["call"]["mode"]), ("cache_miss", "replay"))
        self.assertEqual(len(self.provider.requests), 2)

    def test_the_same_pixels_asked_the_same_way_hit_whenever_they_were_captured(self):
        r = fakes.vision(ident="cam9-000777", at=5, origin="real", people_checked=True)
        self.assertEqual(self.replay(r)[0]["status"], "answer")
        doc, _ = self.replay(fakes.vision(ident="cam9-000777", at=5))
        self.assertEqual((doc["frame_id"], doc["captured_at_ns"]), ("cam9-000777", 5))

    def test_a_changed_pixel_or_query_or_model_misses(self):
        for name, req in {"pixels": fakes.vision(data=b"other"), "labels": fakes.vision(labels=("ball", "cube")),
                          "segment": fakes.vision("vision.detect")}.items():
            with self.subTest(name):
                self.assertEqual(self.replay(req)[0]["reason"], "cache_miss")

    def test_replay_still_refuses(self):
        self.assertEqual(self.replay(fakes.vision(origin="real"))[0]["reason"], "refused")

    def test_replay_with_a_cache_that_holds_nothing_is_a_miss_never_a_call(self):
        gw = Gateway(fakes.registry("http://127.0.0.1:9"), cache=SealedCache([]))
        req = fakes.vision(mode="replay")
        doc, _ = gw.call(req, key=KEY)
        self.assertEqual(doc["reason"], "cache_miss")


if __name__ == "__main__":
    unittest.main()
