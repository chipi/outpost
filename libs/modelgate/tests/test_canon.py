import unittest

from outpost_modelgate import canonical_json, request_sha256

IMAGE_SHA = "2cf24dba5fb0a30e26e83b2ac5b9e29e1b161e5c1fa7425e73043362938b9824"   # sha256sum of "hello"


def key(**over):
    f = dict(segment="vision.point", model="er2", provider_model_id="gemini-robotics-er-2-preview",
             prompt_template_version="sha256:abc", settings={"temperature": 0},
             body={"query": {"labels": ["cube"], "max_items": 10}}, image_sha256=IMAGE_SHA)
    f.update(over)
    return f


class CanonTests(unittest.TestCase):
    def test_canonical_form(self):
        self.assertEqual(canonical_json({"b": 1.0, "a": [2.5, {"z": None, "y": True}]}),
                         b'{"a":[2.5,{"y":true,"z":null}],"b":1}')
        self.assertEqual(canonical_json({"n": [-0.0, 1e22, 0.1, 100.0]}), b'{"n":[0,10000000000000000000000,0.1,100]}')
        self.assertEqual(canonical_json({"s": "café"}), '{"s":"café"}'.encode("utf-8"))
        with self.assertRaises(ValueError):
            canonical_json({"n": float("nan")})

    def test_fixed_hash_of_a_fixed_document(self):
        # the expected values come from `printf '%s' <canonical text> | sha256sum`, not from this code
        self.assertEqual(request_sha256(**key()), "15f202218e13870d1bcaea02885e75478d483c4ecef21a548834ed9c08f2eb33")

    def test_a_text_only_call_hashes_null_and_a_passthrough_body_is_messages(self):
        sha = request_sha256(segment="language.goals", model="planner", provider_model_id="robot-planner",
                             prompt_template_version="sha256:28c7339ead79c720e67160d2f681384ad23a59bf8514c3c2e01d09a4d701441f",
                             settings={"temperature": 0}, image_sha256=None,
                             body={"messages": [{"role": "system", "content": "Be terse."},
                                                {"role": "user", "content": "go to the kitchen"}]})
        self.assertEqual(sha, "12b60345b12de6763b42809675592bc8e44816f8d820e1c747afad2e41e1105a")

    def test_what_changes_the_key_and_what_does_not(self):
        base = request_sha256(**key())
        for name, over in {"pixels": {"image_sha256": "0" * 64}, "alias": {"model": "other"},
                           "provider id": {"provider_model_id": "x"}, "prompt": {"prompt_template_version": "sha256:abd"},
                           "settings": {"settings": {"temperature": 1}}, "segment": {"segment": "vision.detect"},
                           "query": {"body": {"query": {"labels": ["ball"], "max_items": 10}}},
                           "version": {"contract_version": 2}}.items():
            with self.subTest(name):
                self.assertNotEqual(request_sha256(**key(**over)), base)
        # an integral float and an int are one number; key order is not part of the key
        self.assertEqual(request_sha256(**key(settings={"temperature": 0.0})), base)
        self.assertEqual(request_sha256(**key(body={"query": {"max_items": 10, "labels": ["cube"]}})), base)


if __name__ == "__main__":
    unittest.main()
