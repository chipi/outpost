# How wrong, and why: blur, shutters and what you can resolve

## Motion blur

A camera collects light for an exposure time. If the scene moves while it does, the object is drawn
along its path and the picture smears. The smear, in pixels, is how far the object moves during
the exposure divided by what one pixel covers:

$$
\mathrm{blur} = \frac{\mathrm{speed}\cdot\mathrm{exposure}}{\text{metres per pixel}}
$$

The pages read for this lesson give no exposure time for any of the three cameras: a camera sets it
to the light. The lesson tries {{exposure}}, an assumed figure, and an object crossing the view at
{{speed}}, also assumed.

<!-- only: oak, d435 -->
At {{d1}} the smear is {{blur1}}, and at {{d4}} it is {{blur4}}. The farther the object, the fewer
pixels the same movement crosses, so the smear shrinks in inverse proportion to the distance.
<!-- end -->

<!-- only: iphone15pro -->
At {{d1}} the smear is {{blur1_p}}, and at {{d4}} it is {{blur4_p}}. The farther the object, the
fewer pixels the same movement crosses, so the smear shrinks in inverse proportion to the distance.
<!-- end -->

A shorter exposure cuts the smear in proportion, and lets in less light: that is the trade a camera
makes when the room is dark.

## Rolling and global shutter

A **global shutter** exposes every pixel at the same time. A moving object is smeared, but its shape
is kept. A **rolling shutter** exposes and reads the rows one after another, from the top. A row
read later sees the scene later, so a vertical edge that moves sideways is drawn slanted: the
bottom of the picture is shifted from the top by the speed times the time the readout takes,
divided by what a pixel covers.

<!-- only: oak -->
Luxonis's datasheet describes the OAK-D Lite's colour camera as a "color rolling shutter camera" and
its two stereo cameras as "global shutter cameras" (the quotes are in the sources below). So the
colour picture slants a moving edge and the stereo pair does not.

The readout cannot take longer than a frame: at the highest rate the datasheet gives for the
sensor's full size the frame lasts {{frame_t}}, so at {{d2}} the slant of the top row against the
bottom one is at most {{skew2}} for the assumed speed. That is an upper bound from the frame rate,
not a measurement: the datasheet gives no readout time.
<!-- end -->

<!-- only: d435 -->
The D400 datasheet gives a shutter type for a colour sensor only in the table for the D415
(Table 3-18, "Rolling Shutter", the OmniVision OV2740). Table 3-49 names the same part, the OV2740,
as the D435f's colour sensor, but the datasheet does not state the shutter type in a table of the
D435f's own, so the lesson does not state it for this camera. If it is rolling, the readout cannot
take longer than a frame: at the highest rate listed for the largest stream the frame lasts
{{frame_t}}, so at {{d2}} the slant of the top row against the bottom one would be at most
{{skew2}} for the assumed speed. That is an upper bound from the frame rate, not a measurement.
<!-- end -->

<!-- only: iphone15pro -->
Apple's page does not state the main camera's shutter type or its readout time, so the lesson gives
no slant for it. The page does name "second‑generation sensor‑shift optical image stabilization"
(the sources below); that works against the phone's own shake, which is a different matter from an
object moving in the scene.
<!-- end -->

## Resolution against what you can resolve

More pixels over the same view mean each pixel covers less, so finer detail can be told apart. To
see a feature as a feature, and not as a smear of one pixel, it must span about {{across}}: a
rule of thumb from sampling, which needs two samples for the smallest period. So the smallest thing
a camera can tell apart is about that many pixels' footprint.

<!-- only: oak, d435 -->
At {{d1}} that is {{res1}}, and at {{d4}} it is {{res4}}. Two cameras with the same field of view
differ in how many pixels are across it: the one with more pixels across has pixels that cover
proportionally less, and finer detail can be told apart.
<!-- end -->

<!-- only: iphone15pro -->
At {{d1}} that is {{res1_p}}, and at {{d4}} it is {{res4_p}}, if the assumed shape and the assumed
equivalent frame hold.
<!-- end -->

The footprint is only an upper limit on detail. The lens may blur more than a pixel, the colour
filter in front of the sensor means each pixel sees one colour and the others are interpolated,
noise hides faint detail, and compression takes some away. A camera with more pixels has not
always more detail.

## What this lesson ignores

Lens blur and focus, the colour filter and its interpolation, noise, compression, lens distortion,
and any digital zoom, crop or scaling before the image reaches the Workshop. The exposure and the
speed are assumed to show the arithmetic, not read from a unit. The numbers are the makers' nominal
ones, not a measurement of any unit.

## Sources

{{sources}}
