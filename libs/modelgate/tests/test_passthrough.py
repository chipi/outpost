import hashlib
import json
import unittest

from outpost_modelgate import passthrough_record, passthrough_refusal, prompt_template_version, record_request_sha256
from outpost_modelgate.contract import RECORD_KEYS

from fakes import KEY

SYSTEM = "Be terse."
MESSAGES = [{"role": "system", "content": SYSTEM}, {"role": "user", "content": "go to the kitchen"}]
SETTINGS = {"temperature": 0}


def record(**over):
    f = dict(messages=MESSAGES, settings=SETTINGS, model="planner", provider_model_id="robot-planner",
             response_raw='{"choices": []}', started_at_ns=10, latency_ms=3, tokens_in=5, tokens_out=6)
    f.update(over)
    return passthrough_record(**f)


class PassthroughTests(unittest.TestCase):
    def test_prompt_version_is_the_system_message_hash(self):
        want = "sha256:" + hashlib.sha256(SYSTEM.encode()).hexdigest()
        self.assertEqual(want, "sha256:28c7339ead79c720e67160d2f681384ad23a59bf8514c3c2e01d09a4d701441f")
        self.assertEqual(prompt_template_version(MESSAGES), want)
        self.assertEqual(record()["prompt_template_version"], want)
        other = [dict(MESSAGES[0], content="Be verbose."), MESSAGES[1]]
        self.assertNotEqual(prompt_template_version(other), want)

    def test_the_audit_hash_is_section_4s_document_with_messages(self):
        r = record()
        self.assertEqual(r["request_sha256"], "12b60345b12de6763b42809675592bc8e44816f8d820e1c747afad2e41e1105a")
        self.assertEqual(record_request_sha256(r), r["request_sha256"])
        self.assertNotEqual(record(settings={"temperature": 1})["request_sha256"], r["request_sha256"])
        self.assertNotEqual(record(model="other")["request_sha256"], r["request_sha256"])

    def test_the_record_has_the_fields_of_the_table_and_the_passthrough_values(self):
        r = record()
        self.assertEqual(set(r), set(RECORD_KEYS))
        self.assertEqual((r["cost_usd"], r["served_model"]), (None, None))
        self.assertEqual((r["segment"], r["parser_version"], r["answer"], r["image_sha256"]),
                         ("language.goals", "passthrough", None, None))
        self.assertEqual(r["request"], {"messages": MESSAGES, "settings": SETTINGS})
        self.assertEqual((r["mode"], r["status"], r["reason"], r["response_truncated"]), ("live", "answer", None, False))
        self.assertEqual((r["tokens_in"], r["tokens_out"], r["latency_ms"], r["started_at_ns"]), (5, 6, 3, 10))
        self.assertEqual(r["response_raw"], '{"choices": []}')

    def test_a_failed_forward_is_a_no_answer_with_a_reason(self):
        r = record(reason="over_budget", response_raw="")
        self.assertEqual((r["status"], r["reason"]), ("no_answer", "over_budget"))

    def test_provider_text_is_redacted_and_capped(self):
        r = record(response_raw=f"bad key {KEY} Bearer {KEY} sk-...{KEY[-4:]}", secrets=(KEY,))
        for bad in (KEY, KEY[-4:], "sk-"):
            self.assertNotIn(bad, json.dumps(r))
        r = record(response_raw="x" * 100, response_cap=10)
        self.assertEqual((len(r["response_raw"]), r["response_truncated"]), (10, True))

    def test_a_call_whose_first_message_is_not_a_system_message_is_refused(self):
        for name, msgs in {"user first": MESSAGES[::-1], "empty": [], "not a list": "hi",
                           "parts content": [{"role": "system", "content": [{"type": "text", "text": "x"}]}]}.items():
            with self.subTest(name):
                self.assertIsNotNone(passthrough_refusal(msgs))
                with self.assertRaises(ValueError):
                    record(messages=msgs)
        self.assertIsNone(passthrough_refusal(MESSAGES))


if __name__ == "__main__":
    unittest.main()
