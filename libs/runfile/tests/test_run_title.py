"""A run's title, the readable name both pages show for it (the Observatory's run list and Mission Control's runs), made from its kind and
scene: a challenge's scene names its number and seed. Run: cd libs/runfile && uv run python tests/test_run_title.py"""

from runfile.catalog import run_title

failures = []


def check(name, cond, detail=""):
    print(("PASS " if cond else "FAIL ") + name + (f"  [{detail}]" if detail else ""))
    if not cond:
        failures.append(name)


for kind, scene, want in (
        ("challenge", "ch5-s10", "Challenge 5, seed 10"),
        ("challenge", "ch22-s1", "Challenge 22, seed 1"),
        ("exploration", "apartment", "Exploration of the apartment"),
        ("goal-run", "apartment", "Goal run in the apartment"),
        ("recording", "apartment", "Recording in the apartment"),
        ("recording", "unmapped", "Recording, no scene"),
        ("go-to evaluation", "apartment", "Go-to evaluation in the apartment"),
        ("challenge", "odd-scene", "Challenge in the odd-scene"),
        ("goal-run", None, "Goal run"),
        (None, None, "Run")):
    got = run_title(kind, scene)
    check(f"{kind!r} in {scene!r} is {want!r}", got == want, got)

print("FAIL" if failures else "PASS", "test_run_title")
raise SystemExit(1 if failures else 0)
