# Uncertainty: what else changes the number

## Ambient light

Whatever the detector sees is the lamp's light that came back plus any other light entering it.
In reflected mode, the room is the "other light".

<!-- only: ev3-col -->
LEGO's two documents on this sensor do not say the same. The hardware kit says "The sensor
automatically cancels out any backlight": it turns the LED off and on, measures the backlight, and
subtracts it. The help page says that reflected mode "measures the total amount of light entering
the sensor. This includes the reflection of the red LED, plus any lights in the room." The lesson
cannot tell which one describes a given unit and firmware. The test is to read one surface with
the room lights on and off: if the number moves, the room is in it.
<!-- end -->

<!-- only: nxt-light, nxt-col -->
The documents read give no way to remove the room's light from this sensor's reading, and no figure
for how much it adds. The test is to read one surface with the room lights on and off.
<!-- end -->

Staying close to the surface reduces the room's share: the lamp's light that returns grows as the
sensor nears the surface, and the room's does not. LEGO's help page asks the EV3's reader to stay
close, but not touching, for this reason.

## Surface: shade, gloss and texture

A darker surface returns less of the lamp's light; LEGO's help page says darker shades reflect less
of the red light back. A matte surface scatters light in every direction, so the detector gets a
share. A glossy surface sends most of it one way, like a mirror, and the detector gets a lot if
it is in that direction, or little if it is not. A rough or patterned surface changes the reading
from place to place within one spot. LEGO gives no figure for gloss or texture, and the lesson
gives none.

## Calibrating with a black and a white reference

Two surfaces anchor a scale: the darkest and the lightest you will meet. Read both with the same
sensor, at the same height, in the same light. Say black reads {{black}} and white {{white}}, in
whatever scale the sensor reports. They are {{span}} apart. A surface that reads {{reading}} is
then at

$$
\mathrm{calibrated} = \frac{\mathrm{reading}-\mathrm{black}}{\mathrm{white}-\mathrm{black}}
\cdot\mathrm{scale}
$$

which is {{cal}}, out of {{scale}}. The lesson picked the straight-line rescale as the simplest
rule that sends black to zero and white to the top; LEGO does not say how its sensor maps the
values between.

The calibration is only as good as the light it was made in. If the room adds {{amb}} to every
reading and the references are not read again, the same surface reads {{cal_stale}}, which is wrong
by {{cal_err}} of {{scale}}. If both references are read again in that light, the added amount
cancels out of the difference and the answer returns to {{cal}}. A threshold chosen in one room is
not valid in another room.

<!-- only: ev3-col -->
LEGO's help page for the colour sensor has calibration modes: after the minimum is set, the sensor
"will report this light intensity as 0 or the value specified", and after the maximum, as {{full}}
or the value specified; a reset restores the default. That is the same two-reference idea, done
inside the sensor.

## A few named colours, or the raw number

In colour mode the sensor reads red, green, blue and the backlight, and reports one of {{ncol}}
named colours, or "no colour": {{outcomes}} numbers. An object that is not one of the {{ncol}} may
be "detected as a similar color", and LEGO's example is an orange that reads as red or yellow, or
as brown or black when it is dark or too far. The names are a coarse choice made inside the sensor:
the documents read do not give its thresholds.

The help page also has a raw reading, one number from 0 up to {{raw_max}}: {{raw_levels}} possible
values, against the {{outcomes}} the colour block gives. The documents read do not say what that
number holds in colour mode, and do not give the red, green and blue values apart.
<!-- end -->

<!-- only: nxt-light -->
## How fine the numbers are

The brick reads this analog sensor through a {{nbits}}-bit converter, so the reading it gets takes
a fixed number of steps, two to the power of {{nbits}}, and nothing in between. Two surfaces whose
light differs by less than one step read the same. The figure belongs to the brick's input, not to
the sensor alone.
<!-- end -->

<!-- only: nxt-col -->
## A range of colours

LEGO's page does not say how many colours the sensor tells apart, or how it names them: "a range of
bright and pastel colors" is the wording. Whatever the set, colours near each other, or dark, or
far away, are the ones that get confused, as for any such sensor. The lesson has no figure for it.
<!-- end -->

## What this lesson ignores

The temperature of the sensor, its age, the colour of the room's light, and the unit-to-unit
differences. The calibration arithmetic is a line, because a straight line is the simplest rule
that needs only two references.

## Sources

{{sources}}
