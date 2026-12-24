# Distance and angle to the surface

## How far from the surface

Light spreads as it leaves a small lamp, so the farther the surface, the less light reaches it, and
of that, the less comes back to the detector. A reading therefore depends on the height of the
sensor above the surface as much as on the surface itself. Move the sensor and the number changes,
though the surface did not.

<!-- only: ev3-col -->
LEGO's hardware developer kit gives a best distance, in its own unit, the "LEGO module distance":
between {{d_min}} and {{d_max}} of them, in reflected and in colour mode alike. The kit does not
give the length of one. With a module taken as {{module}} (assumed, the usual pitch of a LEGO
stud), the range is {{rec_min}} to {{rec_max}}. LEGO's help page adds that, for colour, the object
or surface "should be very close to the sensor (but not touching it)", and that in reflected mode
the sensor "should be positioned close to (but not touching)" the surface, to reduce the effect of
outside light sources.
<!-- end -->

<!-- only: nxt-light, nxt-col -->
The documents read for this sensor give no best height and no curve of reading against height. A
height the lesson assumes, below, stands in for it.
<!-- end -->

The simplest picture of the fall is a point lamp over a flat, even surface, with one assumption:
that the detector's field of view is filled by the patch the lamp lights. Under it, the light that
comes back drops with the square of the height. Take two heights, {{h1}} and {{h2}}, a ratio of
{{h_ratio}}. The idealised law gives, at the greater height, $(h_1/h_2)^{2}$ of the light at the
smaller, which is {{keep}}, one part in {{drop}}. That number shows the shape of the law and is not
what a sensor does at those heights. The assumption fails near the surface: the lamp and the
detector sit a distance apart, and within a height of about that offset (the near-field window) the
detector's field and the lit patch overlap only in part, so the curve may be flat, or may peak and
then fall, instead of rising as the sensor comes closer. The two heights here are chosen small and
may lie inside that window. LEGO publishes no curve and no offset for any of its sensors, so a real
curve has to be measured.

## The spot the sensor sees

The sensor does not read a point: it reads an area. Its size grows with height, so a thin line
seen from higher up is blended with the surface beside it. LEGO gives no spot size or beam angle
for these sensors. To show the growth, the lesson assumes a cone with a half angle of {{half}}: it
covers {{spot1}} across at {{h1}}, and {{spot2}} across at {{h2}}. The width grows in proportion
to the height. At these heights the spot may be smaller than the offset between the lamp and the
detector, which sit side by side (LEGO gives no figure for it, so the lesson cannot say), so the
cone drawn is only a way to show how a spot grows with height, not what a real sensor's lit patch
and field overlap at these heights. A line narrower than the spot is read as a mixture of the line
and its surroundings, so the reading at a line's centre is not the line's own value.

:::figure figures/height-and-spot.svg
A side view of the sensor at two heights over a surface: the cone it sees widens with the height,
and so does the spot on the surface.

Draws: the heights {{h1}} and {{h2}} and the cone's half angle {{half}} are the lesson's own
assumed inputs (LEGO gives none); the spots {{spot1}} and {{spot2}} are its formulas. The heights
are drawn in their ratio and the cone at that half angle, so each spot is in proportion to its
height; the size of the sensor is schematic.
:::

<!-- only: ev3-col -->
The kit prints a figure of the sensor's angular displacement and relative sensitivity. The lesson
reads no number from a figure, so it takes nothing from it, but the figure's existence is the
maker's statement that the angle matters.
<!-- end -->

## The angle to the surface

Tilt the sensor, and the same lamp spreads its light over more of the surface, so each part gets
less. For a matte surface the share of light each part keeps, against facing it squarely, is the
cosine of the tilt. At a tilt of {{tilt}} it is {{tilt_keep}}. The detector is also tilted
against the light it should see, so a real sensor loses more than this. The figure is the
idealisation, to show that the angle matters: a sensor that bounces on its mounting, or a surface
with a slope, will read differently from the flat case.

## What this lesson ignores

The beam's real shape, the lamp's and the detector's positions, a lens in front of either, and the
surface's gloss. The inverse-square fall, the cone, and the cosine are the lesson's own
idealisations, not LEGO's; the numbers they give are only meant to show which way each effect goes.

## Sources

{{sources}}
