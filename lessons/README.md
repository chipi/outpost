# lessons/

The lessons of the Workshop (RFC-0049): one folder per way of measuring, each with a `lesson.json`
and the level files it names (`basics.md`, `uncertainty.md`, `3d.md`). Prose never types a value:
a `{{slot}}` names an input or a formula, and `outpost_workshop.lesson.lint` (run by
`apps/workshop/tests/test_lessons.py`) fails a lesson that breaks the eight checks of RFC-0049
section 3.3 (the eighth: a `sources` list that credits the text and every input). A lesson holds
no robot value and never mentions a robot.

A chart that claims a true angle or shape sets `"equal": true`: the renderer then draws both axes
with the same pixels per unit (every axis of such a chart is in one unit), and `test_charts.py`
measures the angle drawn against the true one. A fact that holds only under a condition (the
lidar's 12 m is for a white target) carries the condition in its quote, and the prose names it.

Formulas are TeX between `$...$` (inline) and `$$...$$` (display), typeset by KaTeX; a number
stays a
`{{slot}}` outside the maths. A figure is an SVG in the lesson's `figures/` folder, named by a block
(`:::figure figures/NAME.svg`, a caption, a `Draws:` paragraph, `:::`); its colours are
`currentColor` and `var(--token)`, and a `data-value="NAME"` text is filled with the API's number.
Checks 9 (the maths) and 10 (the figures) of the lint hold them (RFC-0049, amendment of 2026-12-23).

`constants.json` holds physics only, each constant with its source, its quote and the date it was
read. `stereo-depth` (the OAK's and the D435f's stereo, three levels, nominal values only) is the
first lesson, step L-1, extended to the D435f at L-6. `scanning-lidar` (the RPLIDAR C1, three
levels: `basics`, `geometry`, `uncertainty`) is step L-7. `echo-ranging` (the EV3 and NXT
ultrasonic, three levels: `basics`, `geometry` and `uncertainty`) began as the minimal lesson that
holds the EV3's physics check, step L-2, and was widened in place at L-9 (its id, its place in
`order.json` and its check kept); its facts are LEGO's own, each with its quote, and it has no
`compare` block, because the NXT has no beam to compare. `tof-zones` (the VL53L8CX's zones and the
iPhone's LiDAR by measurement, three levels, step L-8) credits ST's datasheet and Apple's pages in
its `sources`; it has no `compare` block, because the comparison is stereo-shaped, and its levels
are `basics`, `geometry` (the zones) and `uncertainty` (the limits). `inertial` (the CEVA BNO085,
the iPhone 15 Pro's IMU and the EV3 gyro, three levels, the inertial part of step L-8) credits
CEVA's datasheet, LEGO's kit and help page and Apple's page; its `basics` is what an accelerometer
and a gyro measure, `geometry` is a bias integrated into an angle, `uncertainty` is noise against
bias and fusion. It has two `implication` checks (the angle between two readings at the top of the
range) and no `compare` block. Its bias and noise are `assumed` inputs, because no maker of the
three states them.

`light-and-colour` (the EV3 colour sensor, the NXT colour sensor and the NXT light sensor, three
levels, step L-14) credits LEGO's EV3 and NXT hardware developer kits, the EV3 Help pages and the
archived product pages; it has no `compare` block, and the NXT colour sensor's page gained no fact,
because LEGO's product sentence is all the documents read give for it. Its inverse-square fall,
cone of view, cosine of the tilt and two-reference rescale are the lesson's own idealisations and
say so in its `sources`.

`camera-image` (the OAK's and the D435f's colour cameras and the iPhone's main camera, three levels:
`basics`, `geometry`, `uncertainty`, step L-13) credits the OAK's datasheet, RealSense's D400
datasheet and Apple's page in its `sources`. It has no `compare` block (the comparison is
stereo-shaped), two `fact_precision` checks (the vertical field of view of the OAK and of the
D435f), and, for the phone alone, a parallel set of formulas ending in `_p`: Apple gives a pixel
count and a focal length, not a field of view, so its chain starts from two assumed inputs.

A lesson's `checks` entry says which fact of a sensor page it can compute, by the rule
`fact_precision` (agrees when the computed value, rounded to the fact's own figures, equals the
fact) or `implication` (states what a fact implies and judges nothing). The Workshop shows the
result beside the fact.

`detections` (the OAK-D Lite's on-camera detector: boxes, a box's size and distance, the confidence
threshold; three levels: `basics`, `geometry`, `uncertainty`, step L-12) quotes only Luxonis' own
pages, holds no model accuracy and types no checksum, and has no `compare` block.

`recognition` (the OAK's and the D435f's colour cameras: how a model names a thing, how many pixels
a thing gets, how to know whether it is right; three levels) holds no model's score: what the lab's
own test found is on the camera's page. Its first drawing is that test's mug, redrawn in squares. It
has no `compare` block and no `checks`.

`ir-proximity` (the EV3 infrared sensor: a reflected level and not a distance, two parts turned
outward, colour and sunlight, beacon mode as another thing; three levels, step L-15) and `touch`
(the EV3 and NXT touch sensors: a switch, bounce and debounce, how often a program looks, Bumped as
a count of presses; two levels, `basics` and `uncertainty`, step L-16) quote only LEGO's kit, its
Help pages and its archived NXT page. LEGO gives no maximum range for the infrared sensor and no
bounce time or sample rate for a touch sensor, so the first types no range and every number of the
second is `assumed`. Neither has a `compare` block.

`order.json` (`{"order": ["stereo-depth", "scanning-lidar", "echo-ranging", "tof-zones",
"inertial", "detections", "recognition", "camera-image", "light-and-colour", "ir-proximity",
"touch"]}`) is the order the Learn list follows (RFC-0049 section 4: the OAK's stereo first). The
lint refuses an order that names a lesson with no folder, a lesson folder it does not name, a name
given twice and a file that is missing or malformed, so a new lesson step must add its id here.

A lesson that covers several sensors reads each one's page: a fact input's `keys` names another
fact for a sensor (`hfov` is the OAK's `mono_hfov_deg` and the D435f's `depth_hfov_vga_deg`), an
input's `sensors` makes it apply to those sensors only (a formula that builds on it goes with it),
and a level may hold a block `<!-- only: oak -->` ... `<!-- end -->`. A `compare` block says which
assumed inputs and formulas `GET /api/v1/lessons/{id}/compare` sets and reads (the distance, the
disparity error, the disparity read, and the focal length, disparity, error and depth).
