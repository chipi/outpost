import json
import unittest

from outpost_modelgate import Gateway, redact

import fakes
from fakes import HASH64, KEY, LITELLM_401, LITELLM_403, FakeProvider, chat, reply

ECHO = (f"Incorrect API key provided: sk-...{KEY[-4:]}. You sent Authorization: Bearer {KEY}. key={KEY} "
        "other token sk-proj-AbC123_xyz and bearer abc.def")


class RedactTests(unittest.TestCase):
    def test_unit(self):
        out = redact(ECHO, (KEY,))
        for bad in (KEY, KEY[-4:], "sk-", "abc.def", "AbC123"):
            self.assertNotIn(bad, out)
        self.assertIn("Incorrect API key provided", out)
        out = redact(LITELLM_401["error"]["message"], (KEY,))
        for bad in (KEY, KEY[-4:], "sk-", HASH64):
            self.assertNotIn(bad, out)
        self.assertIn("Invalid proxy server token passed", out)
        self.assertNotIn("AIzaSyABCDEFGHIJ1234", redact("key AIzaSyABCDEFGHIJ1234", ("AIzaSyABCDEFGHIJ1234",)))

    def leak_free(self, *docs):
        text = json.dumps(docs)
        for bad in (KEY, KEY[-4:], "sk-", "Bearer ", "abc.def", HASH64):
            self.assertNotIn(bad, text)

    def serve(self, fn, **reg):
        p = FakeProvider(fn)
        self.addCleanup(p.close)
        return Gateway(fakes.registry(p.url, **reg))

    def test_the_real_litellm_401_body_leaves_no_trace(self):
        gw = self.serve(lambda *a: reply(401, LITELLM_401))
        doc, rec = gw.call(fakes.vision(), key=KEY)
        self.assertEqual(doc["reason"], "unavailable")
        self.assertIn("HTTP 401", doc["detail"])
        self.assertIn("Invalid proxy server token", doc["detail"])
        self.leak_free(doc, rec)

    def test_the_real_litellm_403_for_a_model_the_key_may_not_use_is_unavailable_with_its_text(self):
        gw = self.serve(lambda *a: reply(403, LITELLM_403))
        doc, _ = gw.call(fakes.vision(), key=KEY)
        self.assertEqual(doc["reason"], "unavailable")
        self.assertIn("HTTP 403", doc["detail"])
        self.assertIn("key not allowed to access model", doc["detail"])

    def test_a_401_that_echoes_the_key_leaves_no_trace_in_the_answer_or_the_record(self):
        gw = self.serve(lambda *a: reply(401, {"error": {"message": ECHO}}))
        doc, rec = gw.call(fakes.vision(), key=KEY)
        self.assertEqual(doc["reason"], "unavailable")
        self.assertIn("HTTP 401", doc["detail"])
        self.leak_free(doc, rec)

    def test_a_budget_reply_and_a_model_text_that_echo_the_key_are_redacted(self):
        gw = self.serve(lambda *a: reply(400, {"error": {"type": "budget_exceeded", "message": ECHO}}))
        doc, rec = gw.call(fakes.vision(), key=KEY)
        self.assertEqual(doc["reason"], "over_budget")
        self.leak_free(doc, rec)
        gw = self.serve(lambda *a: reply(payload=chat('[{"label": "cube", "point": [1, 2]}] ' + ECHO)))
        doc, rec = gw.call(fakes.vision(), key=KEY)
        self.assertEqual(doc["status"], "answer")
        self.assertIn("[redacted]", rec["response_raw"])
        self.leak_free(doc, rec)
        gw = self.serve(lambda *a: reply(payload=chat("no json here " + ECHO)))
        doc, rec = gw.call(fakes.vision(), key=KEY)
        self.assertEqual(doc["reason"], "parse_failure")
        self.leak_free(doc, rec)

    def test_response_raw_is_capped_and_says_so(self):
        text = '[{"label": "cube", "point": [1, 2]}]' + " pad" * 100
        gw = self.serve(lambda *a: reply(payload=chat(text)), response_cap=64)
        doc, rec = gw.call(fakes.vision(), key=KEY)
        self.assertEqual(doc["status"], "answer")
        self.assertTrue(rec["response_truncated"])
        self.assertLessEqual(len(rec["response_raw"].encode()), 64)
        gw = self.serve(lambda *a: reply(payload=chat(text)))
        self.assertFalse(gw.call(fakes.vision(), key=KEY)[1]["response_truncated"])


if __name__ == "__main__":
    unittest.main()
