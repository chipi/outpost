import json
import unittest

from outpost_modelgate import Gateway, ModelEntry

import fakes
from fakes import KEY, FakeProvider, chat, reply

SEGS = ("vision.point", "vision.detect")


class CoordsTests(unittest.TestCase):
    def gateway(self, text, coords, headers=None, **chat_over):
        p = FakeProvider(lambda *a: reply(payload=chat(text, **chat_over), headers=headers))
        self.addCleanup(p.close)
        self.provider = p
        reg = fakes.registry(p.url, coords=coords)
        return Gateway(reg)

    def test_qwen3_vl_answers_in_0_to_1000_x_first_and_becomes_pixels(self):
        # the box the homelab's robot-vlm gave for a red square at [213, 160, 320, 240] in a 640x480 image (2026-12-25)
        gw = self.gateway('[{"label": "red square", "box": [308, 320, 488, 480]}]', "xy1000")
        doc, _ = gw.call(fakes.vision("vision.detect", labels=("red square",)), key=KEY)
        box = doc["items"][0]["box"]
        got = [box["x0"], box["y0"], box["x1"], box["y1"]]
        for g, want in zip(got, [197.12, 153.6, 312.32, 230.4]):
            self.assertAlmostEqual(g, want, places=6)
        for g, want in zip(got, [213, 160, 320, 240]):
            self.assertAlmostEqual(g, want, delta=20)

    def test_er2_style_0_to_1000_y_first_becomes_pixels_x_first(self):
        gw = self.gateway('[{"point": [500, 250], "label": "cube"}]', "yx1000")
        doc, _ = gw.call(fakes.vision(), key=KEY)
        self.assertEqual((doc["items"][0]["x"], doc["items"][0]["y"]), (160.0, 240.0))
        gw = self.gateway('[{"box": [100, 200, 300, 400], "label": "cube"}]', "yx1000")
        doc, _ = gw.call(fakes.vision("vision.detect"), key=KEY)
        self.assertEqual(doc["items"][0]["box"], {"x0": 128.0, "y0": 48.0, "x1": 256.0, "y1": 144.0})
        self.assertIsNone(doc["items"][0]["confidence"])

    def test_pixels_pass_through_and_the_frame_bounds_them(self):
        gw = self.gateway('[{"label": "cube", "point": [412.5, 233]}]', "pixels")
        self.assertEqual(gw.call(fakes.vision(), key=KEY)[0]["items"][0]["x"], 412.5)
        gw = self.gateway('[{"label": "cube", "point": [641, 233]}]', "pixels")
        self.assertEqual(gw.call(fakes.vision(), key=KEY)[0]["reason"], "parse_failure")

    def test_a_normalised_value_over_1000_is_a_parse_failure(self):
        for coords in ("xy1000", "yx1000"):
            gw = self.gateway('[{"label": "cube", "point": [1001, 5]}]', coords)
            self.assertEqual(gw.call(fakes.vision(), key=KEY)[0]["reason"], "parse_failure")

    def test_the_prompt_asks_for_the_models_convention_and_it_is_in_the_key(self):
        keys, prompts = {}, {}
        for coords in ("pixels", "xy1000", "yx1000"):
            gw = self.gateway("[]", coords)
            doc, rec = gw.call(fakes.vision(), key=KEY)
            keys[coords] = doc["call"]["request_sha256"]
            prompts[coords] = self.provider.requests[0][2]["messages"][0]["content"][0]["text"]
        self.assertEqual(len(set(keys.values())), 3)
        self.assertIn("in pixels", prompts["pixels"])
        self.assertIn("normalised to 0 to 1000", prompts["xy1000"])
        self.assertIn('"point": [x, y]', prompts["xy1000"])
        self.assertIn('"point": [y, x]', prompts["yx1000"])

    def test_an_unknown_convention_is_refused_at_registration(self):
        with self.assertRaises(ValueError):
            ModelEntry("m", "p", "openai", "http://127.0.0.1:1", SEGS, coords="polar")


class UsageTests(unittest.TestCase):
    HEADERS = {"x-litellm-response-cost": "6.78e-05", "x-litellm-key-spend": "0.42", "x-litellm-key-max-budget": "10.0",
               "x-litellm-model-name": "openrouter/qwen/qwen3-vl-30b-a3b-instruct", "x-litellm-call-id": "call-abc-123",
               "llm_provider-set-cookie": "secret-cookie=1"}

    def call(self, headers, **chat_over):
        p = FakeProvider(lambda *a: reply(payload=chat("[]", **chat_over), headers=headers))
        self.addCleanup(p.close)
        meta = {}
        doc, rec = Gateway(fakes.registry(p.url)).call(fakes.vision(), key=KEY, meta=meta)
        return doc, rec, meta

    def test_cost_comes_from_usage_and_the_headers_fill_the_rest(self):
        doc, rec, meta = self.call(self.HEADERS, cost=1e-4)
        self.assertEqual(meta, {"cost_usd": 1e-4, "key_spend_usd": 0.42, "key_max_budget_usd": 10.0,
                                "served_model": "openrouter/qwen/qwen3-vl-30b-a3b-instruct"})

    def test_the_cost_header_is_the_fallback(self):
        _, _, meta = self.call(self.HEADERS)
        self.assertEqual(meta["cost_usd"], 6.78e-05)

    def test_no_header_value_reaches_the_answer_or_the_record_and_a_bare_reply_has_no_meta(self):
        doc, rec, _ = self.call(self.HEADERS, cost=1e-4)
        text = json.dumps([doc, rec])
        for bad in ("call-abc-123", "secret-cookie", "llm_provider", "x-litellm"):
            self.assertNotIn(bad, text)
        self.assertEqual(rec["provider_model_id"], "robot-vlm")
        self.assertEqual(self.call({})[2], {})


if __name__ == "__main__":
    unittest.main()
