# lessons/

The lessons of the Workshop (RFC-0049): one folder per way of measuring, each with a `lesson.json`
and the level files it names (`basics.md`, `uncertainty.md`, `3d.md`). Prose never types a value:
a `{{slot}}` names an input or a formula, and `outpost_workshop.lesson.lint` (run by
`apps/workshop/tests/test_lessons.py`) fails a lesson that breaks the seven checks of RFC-0049
section 3.3. A lesson holds no robot value and never mentions a robot.

`constants.json` holds physics only, each constant with its source, its quote and the date it was
read. There is no lesson here yet: the first, stereo depth for the OAK, is step L-1.
