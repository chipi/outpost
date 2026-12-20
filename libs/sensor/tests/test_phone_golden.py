"""The phone wire's golden files (apps/phone/golden/, made by phone_golden.py from the codec): the committed files are what the codec makes now, each binary file decodes to the
header the index names, and the files in the folder are exactly the ones the index lists. The app's Swift encoder reads the same files."""

import json
import tempfile
import unittest
from pathlib import Path

from outpost_sensor import phonewire

import phone_golden
from phone_golden import GOLDEN


class Golden(unittest.TestCase):
    def test_the_committed_files_are_what_the_codec_makes(self):
        made = phone_golden.build()
        for name, data in made.items():
            with self.subTest(name):
                self.assertTrue((GOLDEN / name).is_file(), f"{name} is not committed: run `uv run python tests/phone_golden.py`")
                self.assertEqual((GOLDEN / name).read_bytes(), data, f"{name} differs from the codec's: regenerate after a deliberate wire change")
        committed = {p.name for p in GOLDEN.iterdir() if p.suffix in (".bin", ".json")}
        self.assertEqual(committed, set(made), "a committed golden file the codec no longer makes, or one it makes that is not committed")

    def test_regenerating_writes_the_same_folder(self):
        with tempfile.TemporaryDirectory() as tmp:
            phone_golden.write(Path(tmp))
            self.assertEqual({p.name: p.read_bytes() for p in Path(tmp).iterdir()}, {n: (GOLDEN / n).read_bytes() for n in phone_golden.build()})

    def test_every_binary_file_decodes_to_its_indexed_header_and_covers_every_type(self):
        index = json.loads((GOLDEN / "index.json").read_text())
        self.assertEqual(index["wire"], phonewire.WIRE)
        seen = set()
        for entry in index["files"]:
            if entry["kind"] != "binary":
                continue
            header, payload = phonewire.unpack((GOLDEN / entry["file"]).read_bytes())
            self.assertEqual(header, entry["header"], entry["file"])
            self.assertEqual(len(payload), entry["payload_bytes"], entry["file"])
            seen.add(header["type"])
        self.assertEqual(seen, set(phonewire.TYPES))

    def test_the_control_and_error_files_are_what_the_codec_and_the_phone_say(self):
        index = {e["file"]: e for e in json.loads((GOLDEN / "index.json").read_text())["files"]}
        for name in ("control_start.json", "control_stop.json"):
            text = (GOLDEN / name).read_text()
            self.assertEqual(json.loads(text), index[name]["message"])
            verb, types = phonewire.control(text)
            self.assertEqual(types, index[name]["message"][verb])
        self.assertEqual(list(json.loads((GOLDEN / "error.json").read_text())), ["error"])


if __name__ == "__main__":
    unittest.main()
