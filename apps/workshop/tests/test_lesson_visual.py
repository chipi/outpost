"""The lessons made visual (RFC-0049 amendment of 2026-12-23): formulas as TeX between `$...$` and `$$...$$`, figures as SVG files named by a `:::figure` block, and the lint's
checks 9 (the maths) and 10 (the figures). Standard library only; the real KaTeX parses every formula when `node` is installed (the page tests parse them in a browser otherwise)."""
import json
import os
import re
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

from outpost_workshop import lesson as L, lessonview as V
from test_lessons import BASICS, GOOD, LESSONS, REPO, SENSORS, Tree

KATEX = REPO / "libs" / "web" / "vendor" / "npm" / "katex@0.19.1" / "dist"
SVG = '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 100 50"><line x1="0" y1="25" x2="100" y2="25" stroke="currentColor"/><text x="5" y="10" fill="var(--text-2)" data-value="c"></text></svg>'
FIGURE = ":::figure figures/echo.svg\nThe out-and-back path, drawn by the lesson's own geometry.\n\nIt draws {{c}}, read from the constants.\n:::\n"


class MathLint(Tree, unittest.TestCase):
    def test_inline_and_display_maths_are_found(self):
        spans, bad = L.math_spans("so $t = 2 d / c$ and\n\n$$\nZ = \\frac{f B}{d}\n$$\n\nand \\$5 is money")
        self.assertEqual(bad, [])
        self.assertEqual([(k, t.strip()) for k, t, _ in spans], [("inline", "t = 2 d / c"), ("display", "Z = \\frac{f B}{d}")])

    def test_an_unclosed_inline_formula_is_refused(self):
        _, bad = L.math_spans("the time $t = 2 d / c is long")
        self.assertEqual(len(bad), 1)

    def test_an_unclosed_display_formula_is_refused(self):
        _, bad = L.math_spans("$$\nZ = f\n\nand the next paragraph")
        self.assertEqual(len(bad), 1)

    def test_an_inline_formula_does_not_run_across_a_blank_line(self):
        _, bad = L.math_spans("a $x\n\ny$ b")
        self.assertTrue(bad)

    def test_a_lesson_with_good_maths_is_clean(self):
        self.write(basics=BASICS.replace("`t = 2 * range_max / c`", "$t = 2\\,d/c$") + "\n$$\nw = 2 d \\tan\\frac{\\theta}{2}\n$$\n")
        self.assertEqual(self.lint(), [])

    def test_9_a_dollar_that_never_closes(self):
        self.only9(BASICS + "\nthe time $t = 2 d is long\n")

    def test_9_a_slot_inside_a_formula(self):
        self.only9(BASICS + "\nthe time $t = {{t}}$ is long\n")

    def test_9_a_display_that_never_closes(self):
        self.only9(BASICS + "\n$$\nt = 2 d / c\n")

    def only9(self, basics):
        self.write(basics=basics)
        self.assertEqual(self.checks(), [9])


class FigureLint(Tree, unittest.TestCase):
    def write_fig(self, svg=SVG, block=FIGURE, name="echo.svg"):
        d = self.write(basics=BASICS + "\n" + block)
        (d / "figures").mkdir(exist_ok=True)
        if svg is not None:
            (d / "figures" / name).write_text(svg)

    def test_a_figure_with_a_caption_a_file_and_a_known_value_is_clean(self):
        self.write_fig()
        self.assertEqual(self.lint(), [])

    def test_10_a_figure_whose_file_is_missing(self):
        self.write_fig(svg=None)
        self.assertEqual(self.checks(), [10])

    def test_10_a_figure_with_no_caption(self):
        self.write_fig(block=":::figure figures/echo.svg\n:::\n")
        self.assertEqual(self.checks(), [10])

    def test_10_a_figure_outside_the_lessons_folder(self):
        self.write_fig(block=":::figure ../../constants.json\nA caption.\n:::\n")
        self.assertEqual(self.checks(), [10])

    def test_10_an_svg_that_is_not_xml(self):
        self.write_fig(svg="<svg viewBox='0 0 1 1'><g></svg>")
        self.assertEqual(self.checks(), [10])

    def test_10_an_svg_with_a_script_a_handler_or_an_outside_address(self):
        for bad in ('<script>1</script>', '<g onclick="x()"/>', '<image href="https://x.example/a.png"/>', '<a xlink:href="javascript:1"/>', '<style>@import url(x.css);</style>'):
            self.write_fig(svg=SVG.replace("</svg>", bad + "</svg>").replace("<svg ", '<svg xmlns:xlink="http://www.w3.org/1999/xlink" ', 1))
            self.assertEqual(self.checks(), [10], bad)

    def test_10_an_svg_with_a_colour_of_its_own(self):
        for bad in ('stroke="#ff0000"', 'fill="rgb(1,2,3)"', 'style="fill:red"', 'fill="red"'):
            self.write_fig(svg=SVG.replace('stroke="currentColor"', bad, 1))
            self.assertEqual(self.checks(), [10], bad)

    def test_10_an_svg_with_no_viewbox(self):
        self.write_fig(svg=SVG.replace('viewBox="0 0 100 50"', ""))
        self.assertEqual(self.checks(), [10])

    def test_10_a_value_slot_that_names_nothing(self):
        self.write_fig(svg=SVG.replace('data-value="c"', 'data-value="ghost"'))
        self.assertEqual(self.checks(), [10])

    def test_10_a_figure_file_no_level_names(self):
        d = self.write()
        (d / "figures").mkdir()
        (d / "figures" / "stray.svg").write_text(SVG)
        self.assertEqual(self.checks(), [10])

    def test_4_a_number_with_a_unit_in_a_caption(self):
        self.write_fig(block=FIGURE.replace("The out-and-back path", "The path of 251 cm"))
        self.assertEqual(self.checks(), [4])

    def test_a_slot_in_a_caption_counts_as_used(self):
        self.write_fig(block=FIGURE.replace("It draws {{c}}", "It draws {{c}}"))
        self.assertEqual(self.lint(), [])


class ReadingLint(Tree, unittest.TestCase):
    def only12(self, fn):
        self.write(self.mutated(fn))
        self.assertEqual(self.checks(), [12])

    def test_12_no_reading(self):
        self.only12(lambda d: d.pop("further_reading"))

    def test_12_one_source_is_too_few_and_six_too_many(self):
        self.only12(lambda d: d["further_reading"].pop())
        self.only12(lambda d: d["further_reading"].extend([{**d["further_reading"][0], "url": f"https://example.org/{i}"} for i in range(4)]))

    def test_12_an_entry_without_its_covers_line_or_year_or_link(self):
        for key in ("covers", "year", "url", "venue", "authors", "title"):
            self.only12(lambda d, key=key: d["further_reading"][0].pop(key))

    def test_12_a_link_that_is_not_https_and_a_link_given_twice(self):
        self.only12(lambda d: d["further_reading"][0].update(url="http://example.org/echoes"))
        self.only12(lambda d: d["further_reading"][1].update(url=d["further_reading"][0]["url"]))

    def test_the_answer_carries_the_reading(self):
        d = Rendered.render(Rendered(), "stereo-depth", "oak")
        self.assertTrue(2 <= len(d["further_reading"]) <= 5)
        self.assertTrue(all(e["url"].startswith("https://") and e["covers"] for e in d["further_reading"]))


class Rendered(unittest.TestCase):
    def __init__(self, *a, **k):
        super().__init__(*a, **k)
        self.setUp()

    def setUp(self):
        self.lessons, self.constants = V.read(LESSONS)[0], V.read(LESSONS)[2]
        self.pages = {}

    def render(self, lid, sid):
        pages = L.sensor_pages(SENSORS)
        return V.render(LESSONS / lid, self.lessons[lid], pages[sid], self.constants, pages)

    def test_a_lesson_answers_with_the_svg_text_of_each_figure_its_levels_name(self):
        d = self.render("stereo-depth", "oak")
        named = set(re.findall(r"^:::figure (\S+)", "".join(lv["markdown"] for lv in d["levels"]), re.M))
        self.assertTrue(named)
        self.assertEqual(set(d["figures"]), named)
        for name, svg in d["figures"].items():
            self.assertTrue(svg.lstrip().startswith("<svg"), name)

    def test_a_caption_slot_is_filled_like_any_other(self):
        d = self.render("stereo-depth", "oak")
        self.assertNotIn("{{", "".join(lv["markdown"] for lv in d["levels"]))


class Symbols(unittest.TestCase):
    def test_a_name_is_typeset_as_the_symbol_a_reader_would_write(self):
        for name, want in {"f": "f", "B": "B", "uL": "u_{L}", "Z2": "Z_{2}", "Z_back": "Z_{\\mathrm{back}}", "hfov": "\\mathrm{hfov}",
                           "range_max": "\\mathrm{range}_{\\mathrm{max}}", "post_angle_far": "\\mathrm{post}_{\\mathrm{angle},\\mathrm{far}}", "d_example": "d_{\\mathrm{example}}"}.items():
            self.assertEqual(V.symbol(name, {}), want, name)

    def test_every_symbol_of_every_lesson_is_typeset_by_the_real_katex(self):
        node = shutil.which("node")
        if not node:
            self.skipTest("node is not installed: the page tests parse every symbol in a browser")
        pages, syms = L.sensor_pages(SENSORS), set()
        for lid, x in V.read(LESSONS)[0].items():
            for sid in x["sensors"]:
                syms |= {(n, e["tex"]) for n, e in V.render(LESSONS / lid, x, pages[sid], V.read(LESSONS)[2], pages)["values"].items()}
        self.assertGreater(len(syms), 200)
        with tempfile.TemporaryDirectory(dir=os.environ.get("TMPDIR")) as t:
            js = Path(t) / "parse.js"
            js.write_text("const katex = require(process.argv[2]);\nconst bad = [];\nfor (const [n, tex] of JSON.parse(require('fs').readFileSync(0, 'utf8')))\n"
                          "  try { katex.renderToString(tex, { throwOnError: true, strict: 'error' }); } catch (e) { bad.push([n, tex, e.message]); }\nconsole.log(JSON.stringify(bad));\n")
            r = subprocess.run([node, str(js), str(KATEX / "katex.min.js")], input=json.dumps(sorted(syms)), capture_output=True, text=True, check=True)
        self.assertEqual(json.loads(r.stdout), [])

    def test_a_lesson_may_give_the_symbol_of_a_name(self):
        self.assertEqual(V.symbol("dZ", {"tex": "\\Delta Z"}), "\\Delta Z")

    def test_a_values_entry_carries_its_symbol(self):
        d = Rendered.render(Rendered(), "stereo-depth", "oak")
        self.assertEqual((d["values"]["B"]["tex"], d["values"]["uL"]["tex"]), ("B", "u_{L}"))

    def test_a_tex_key_is_accepted_on_an_input_and_a_formula_and_must_be_a_string(self):
        doc = json.loads(json.dumps(GOOD))
        doc["inputs"]["range_max"]["tex"] = "d_{\\max}"
        doc["formulas"]["t"]["tex"] = "t_1"
        self.assertEqual(L._wrap.__name__, "_wrap")
        root = Path(tempfile.mkdtemp(dir=os.environ.get("TMPDIR")))
        self.addCleanup(shutil.rmtree, root, True)
        t = root / "tex-lesson"
        t.mkdir()
        (t / "lesson.json").write_text(json.dumps({**doc, "id": "tex-lesson", "levels": [{"id": "basics", "title": "B", "file": "basics.md"}]}))
        (t / "basics.md").write_text(BASICS)
        self.assertEqual(L.load_lesson(t)["inputs"]["range_max"]["tex"], "d_{\\max}")
        doc["formulas"]["t"]["tex"] = 5
        (t / "lesson.json").write_text(json.dumps({**doc, "id": "tex-lesson", "levels": [{"id": "basics", "title": "B", "file": "basics.md"}]}))
        with self.assertRaises(L.LessonError):
            L.load_lesson(t)


class RealLessons(unittest.TestCase):
    def files(self):
        return sorted(p for p in LESSONS.glob("*/*.md"))

    def test_the_real_lessons_lint_clean(self):
        self.assertEqual([str(p) for p in L.lint(LESSONS, SENSORS, REPO / "robots")], [])

    def test_no_formula_is_left_as_inline_code(self):
        left = [f"{f.parent.name}/{f.name}:{n}: {line.strip()[:70]}" for f in self.files() for n, line in enumerate(f.read_text().splitlines(), 1)
                if re.search(r"`[^`]*(?:[=*/^]|\bsqrt\b|\btan\b|\batan\b|\bcos\b)[^`]*`", line)]
        self.assertEqual(left, [])

    def test_every_real_lesson_has_two_to_five_sources_to_read(self):
        for d in sorted(p for p in LESSONS.iterdir() if p.is_dir()):
            fr = json.loads((d / "lesson.json").read_text())["further_reading"]
            self.assertTrue(2 <= len(fr) <= 5, d.name)

    def test_every_lesson_has_one_to_three_figures_each_used(self):
        for d in sorted(p for p in LESSONS.iterdir() if p.is_dir()):
            named = [m for f in d.glob("*.md") for m in re.findall(r"^:::figure (\S+)", f.read_text(), re.M)]
            on_disk = sorted(f"figures/{p.name}" for p in (d / "figures").glob("*.svg")) if (d / "figures").is_dir() else []
            self.assertTrue(1 <= len(named) <= 3, (d.name, named))
            self.assertEqual(sorted(named), on_disk, d.name)

    def test_every_formula_is_typeset_by_the_real_katex(self):
        node = shutil.which("node")
        if not node:
            self.skipTest("node is not installed: the page tests parse every formula in a browser")
        spans = [{"f": f"{f.parent.name}/{f.name}", "display": k == "display", "tex": t} for f in self.files() for k, t, _ in L.math_spans(f.read_text())[0]]
        self.assertGreater(len(spans), 60)
        with tempfile.TemporaryDirectory(dir=os.environ.get("TMPDIR")) as t:
            js = Path(t) / "parse.js"
            js.write_text("const katex = require(process.argv[2]);\nconst bad = [];\nfor (const s of JSON.parse(require('fs').readFileSync(0, 'utf8')))\n"
                          "  try { katex.renderToString(s.tex, { displayMode: s.display, throwOnError: true, strict: 'error' }); } catch (e) { bad.push([s.f, s.tex, e.message]); }\n"
                          "console.log(JSON.stringify(bad));\n")
            r = subprocess.run([node, str(js), str(KATEX / "katex.min.js")], input=json.dumps(spans), capture_output=True, text=True, check=True)
        self.assertEqual(json.loads(r.stdout), [])


class Vendored(unittest.TestCase):
    def test_katex_is_pinned_with_its_licence_and_its_fonts(self):
        self.assertTrue((KATEX / "katex.min.js").is_file() and (KATEX / "katex.min.css").is_file())
        self.assertGreaterEqual(len(list((KATEX / "fonts").glob("*.woff2"))), 15)
        self.assertIn("MIT", (KATEX.parents[1] / "LICENSE-katex.txt").read_text())
        readme = (KATEX.parents[1] / "README.md").read_text()
        for f in ("katex.min.js", "katex.min.css"):
            self.assertIn(__import__("hashlib").sha256((KATEX / f).read_bytes()).hexdigest(), readme)
