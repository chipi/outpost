# lessons/

The lessons of the Workshop (RFC-0049): one folder per way of measuring, each with a `lesson.json`
and the level files it names (`basics.md`, `uncertainty.md`, `3d.md`). Prose never types a value:
a `{{slot}}` names an input or a formula, and `outpost_workshop.lesson.lint` (run by
`apps/workshop/tests/test_lessons.py`) fails a lesson that breaks the eight checks of RFC-0049
section 3.3 (the eighth: a `sources` list that credits the text and every input). A lesson holds
no robot value and never mentions a robot.

`constants.json` holds physics only, each constant with its source, its quote and the date it was
read. `stereo-depth` (the OAK's stereo, three levels, nominal values only) is the first lesson,
step L-1. `echo-ranging` (the EV3 ultrasonic, one level) is the minimal lesson that holds that
sensor's physics check, step L-2; the rest of the ultrasonic lesson is later (L-9).

A lesson's `checks` entry says which fact of a sensor page it can compute, by the rule `fact_precision`
(agrees when the computed value, rounded to the fact's own figures, equals the fact) or `implication`
(states what a fact implies and judges nothing). The Workshop shows the result beside the fact.

`order.json` (`{"order": ["stereo-depth", "echo-ranging"]}`) is the order the Learn list follows (RFC-0049
section 4: the OAK's stereo first). The lint refuses an order that names a lesson with no folder, a
lesson folder it does not name, a name given twice and a file that is missing or malformed, so a new
lesson step must add its id here.
