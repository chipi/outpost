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


BODY = {"query": {"labels": ["cube"], "max_items": 10}, "frame": {"width": 640, "height": 480}}


def key_of(image="a" * 64, body=BODY):
    return request_sha256(segment="vision.point", model="lite", provider_model_id="robot-vlm",
                          prompt_template_version="p1", settings={}, body=body, image_sha256=image)


def minimal_record(image="a" * 64, started=3, x=1, **over):
    call = {"contract_version": 1, "mode": "live", "status": "answer", "reason": None, "request_sha256": key_of(image),
            "image_sha256": image, "latency_ms": 7, "tokens_in": 1, "tokens_out": 2, "started_at_ns": started}
    r = dict(call, segment="vision.point", model="lite", provider_model_id="robot-vlm", settings={},
             prompt_template_version="p1", parser_version="v1", request=BODY, response_raw="",
             response_truncated=False, cost_usd=None, served_model=None,
             answer={"contract_version": 1, "status": "answer", "segment": "vision.point", "frame_id": "f",
                     "captured_at_ns": 1, "model": "lite", "items": [{"label": "cube", "x": x, "y": 2, "confidence": None}]})
    r.update(over)
    return r


class SealedCacheTests(unittest.TestCase):
    def test_identity_is_a_fixed_hash_over_the_sorted_records(self):
        r = minimal_record()
        cache = SealedCache([r])
        self.assertEqual(cache.sha256, sha256_hex(canonical_json([r])))
        # from `printf '%s' <the canonical text of [r]> | sha256sum`
        self.assertEqual(r["request_sha256"], "3686c082bccc351dcdb632f3854764b1fec8812fd926fe573b541cd6d65203f2")
        self.assertEqual(cache.sha256, "83cf88fe94e81240b4dc7432e6b87a02820bb683b5dbe8e5b49f1d8382117120")
        self.assertEqual(cache.short, cache.sha256[:8])

    def test_order_does_not_matter_and_a_change_does(self):
        a, b = minimal_record(), minimal_record(image="b" * 64)
        self.assertEqual(SealedCache([a, b]).sha256, SealedCache([b, a]).sha256)
        self.assertNotEqual(SealedCache([minimal_record(x=99)]).sha256, SealedCache([a]).sha256)

    def test_a_mismatched_identity_is_refused(self):
        good = SealedCache([minimal_record()]).sha256
        SealedCache([minimal_record()], expected_sha256=good)
        with self.assertRaisesRegex(CacheError, "identity"):
            SealedCache([minimal_record(x=99)], expected_sha256=good)

    def test_records_that_are_not_sealable(self):
        bad_answer = minimal_record()
        bad_answer["answer"]["items"][0]["x"] = 9999
        no_items = minimal_record()
        del no_items["answer"]["items"]
        cases = {"no answer": minimal_record(status="no_answer", reason="timeout"),
                 "replay record": minimal_record(mode="replay"),
                 "key does not recompute": minimal_record(settings={"temperature": 1}),
                 "answer outside the frame": bad_answer, "answer without items": no_items,
                 "missing field": {k: v for k, v in minimal_record().items() if k != "request"},
                 "not a dict": 5, "bad hex": minimal_record(request_sha256="Z" * 64)}
        for name, rec in cases.items():
            with self.subTest(name), self.assertRaises(CacheError):
                SealedCache([rec])

    def test_duplicates_keep_the_earliest_in_any_order_and_are_counted(self):
        early, late = minimal_record(started=1, x=1), minimal_record(started=2, x=2)
        for order in ([early, late], [late, early]):
            c = SealedCache(order)
            self.assertEqual((len(c), c.duplicates), (1, 1))
            self.assertEqual(c.lookup(early["request_sha256"])["items"][0]["x"], 1)
        self.assertEqual(SealedCache([early, late]).sha256, SealedCache([late, early]).sha256)
        self.assertEqual(SealedCache([early]).duplicates, 0)

    def test_lookup_returns_a_copy(self):
        c = SealedCache([minimal_record()])
        c.lookup(minimal_record()["request_sha256"])["items"][0]["x"] = 500
        self.assertEqual(c.lookup(minimal_record()["request_sha256"])["items"][0]["x"], 1)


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
