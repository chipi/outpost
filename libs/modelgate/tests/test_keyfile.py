import os
import pathlib
import subprocess
import sys
import tempfile
import unittest

from outpost_modelgate.keyfile import KeyFileError, read_key_file

SRC = pathlib.Path(__file__).resolve().parents[1] / "src" / "outpost_modelgate"
SECRET = "sk-fake-canary-for-tests-9999"


class KeyFileTests(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.addCleanup(self.dir.cleanup)

    def file(self, content, mode=0o600):
        p = os.path.join(self.dir.name, "key")
        with open(p, "w") as f:
            f.write(content)
        os.chmod(p, mode)
        return p

    def test_a_0600_file_with_a_trailing_newline_gives_the_key(self):
        self.assertEqual(read_key_file(self.file(SECRET + "\n")), SECRET)
        self.assertEqual(read_key_file(self.file(SECRET)), SECRET)
        self.assertEqual(read_key_file(pathlib.Path(self.file(SECRET + "\n", 0o400))), SECRET)

    def test_a_group_or_world_accessible_file_is_refused_without_echoing_the_key(self):
        for mode in (0o640, 0o604, 0o644, 0o660, 0o666, 0o610):
            with self.subTest(oct(mode)), self.assertRaises(KeyFileError) as cm:
                read_key_file(self.file(SECRET + "\n", mode))
            self.assertNotIn(SECRET, str(cm.exception))

    def test_other_bad_files(self):
        for name, path in {"relative": "key", "missing": os.path.join(self.dir.name, "none"),
                           "directory": self.dir.name, "empty": self.file(""), "blank": self.file("\n"),
                           "two lines": self.file(SECRET + "\nmore\n"), "space": self.file("a b\n"),
                           "double newline": self.file(SECRET + "\n\n")}.items():
            with self.subTest(name), self.assertRaises(KeyFileError) as cm:
                read_key_file(path)
            self.assertNotIn(SECRET, str(cm.exception))


class CallPathTests(unittest.TestCase):
    def test_importing_the_gateway_does_not_import_the_key_reader(self):
        code = ("import sys, outpost_modelgate\n"
                "from outpost_modelgate import Gateway\n"
                "assert 'outpost_modelgate.keyfile' not in sys.modules, 'the call path imported keyfile'")
        subprocess.run([sys.executable, "-c", code], check=True, capture_output=True, text=True)

    def test_no_module_but_the_helper_reads_the_environment_or_a_file_or_imports_the_helper(self):
        import ast
        for path in SRC.glob("*.py"):
            if path.name == "keyfile.py":
                continue
            for node in ast.walk(ast.parse(path.read_text())):
                found = None
                if isinstance(node, ast.Attribute) and node.attr in ("environ", "environb", "getenv"):
                    found = node.attr
                elif isinstance(node, ast.Name) and node.id == "open":
                    found = "open"
                elif isinstance(node, ast.ImportFrom) and "keyfile" in ((node.module or "") + ",".join(a.name for a in node.names)):
                    found = "keyfile"
                with self.subTest(f"{path.name}:{getattr(node, 'lineno', 0)}"):
                    self.assertIsNone(found)

    def test_the_package_imports_nothing_of_the_lab(self):
        import ast
        std = set(sys.stdlib_module_names)
        for path in SRC.glob("*.py"):
            for node in ast.walk(ast.parse(path.read_text())):
                names = [a.name for a in node.names] if isinstance(node, ast.Import) else \
                    [node.module or ""] if isinstance(node, ast.ImportFrom) and node.level == 0 else []
                for n in names:
                    with self.subTest(f"{path.name}: {n}"):
                        self.assertIn(n.split(".")[0], std)


if __name__ == "__main__":
    unittest.main()
