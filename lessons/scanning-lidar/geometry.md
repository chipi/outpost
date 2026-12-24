# The scan as points

## The angular step

The maker gives the sample rate as {{rate}}, the number of measurements each second, and the rate
of turning as {{freq}}, the number of turns each second, which is its typical figure. (The maker's
spec table calls the turning rate "Sample Frequency" and the measurements "Sample Rate"; the lesson
reads them so, and the check below shows that the reading fits the maker's angular resolution.)
In one turn the sensor makes

$$
\mathrm{points} = \frac{\mathrm{rate}}{\mathrm{freq}}
$$

which is {{points}} measurements. Spread over the {{cover}} of a full turn, neighbouring
measurements are

$$
\mathrm{step} = \frac{\mathrm{coverage}}{\mathrm{points}}
$$

apart, which is {{step}}. The maker gives the angular resolution as {{maker_step}}. The Workshop
computes the step from the page's own facts and says beside the maker's fact whether it agrees to
the figures the maker gives.

The maker does not give one turning rate but a range, from {{freq_min}} to {{freq_max}}. With the
same measurements each second, a slower turn puts more points in a turn: at {{freq_min}} there are
{{points_slow}} points and the step is {{step_slow}}; at {{freq_max}} there are {{points_fast}}
points and the step is {{step_fast}}. The page's resolution holds at the typical speed only.

## Points thin with distance

The angle between neighbouring points is fixed. The space between them is not: the farther the
wall, the wider the wedge of the scan that falls between two points. On a flat wall that faces the
sensor, the beam to the wall's nearest point is along the wall's normal, and the range and the
perpendicular distance from the sensor to the wall are the same number $d$. There the gap between
two neighbouring points either side of the normal is

$$
\mathrm{gap} = 2\,d\tan\frac{\mathrm{step}}{2}
$$

At {{d1}} it is {{gap1}}, at {{d4}} it is {{gap4}}, and at the maker's farthest distance for a
white target, {{range_max}}, it is {{gap12}}. Four times the distance is four times the gap: the
gap grows in a straight line with the distance. Anything narrower than the gap can fall between two
points and not be seen at all, and a thin chair leg {{range_max}} away may be hit by one beam or by
none.

Away from the normal the gap is wider. Call $p$ the perpendicular distance from the sensor to the
wall, and $\theta$ the angle between a beam and the wall's normal: the beam's angle of incidence on
the wall. It is the same angle whether the wall is tilted to the sensor or the beam is off the
wall's normal because it points to one side of the nearest point. That beam travels the **range**
$r = p/\cos\theta$, longer than $p$, and it meets the wall at a slant, so neighbouring points are

$$
\mathrm{gap} \approx \frac{p\,\mathrm{step}}{\cos^{2}\theta} = \frac{r\,\mathrm{step}}{\cos\theta}
$$

apart (the step in radians). At $\theta = 0$ this is the first formula's small-angle form. For the
wall {{d4}} away (perpendicular) seen {{theta}} off its normal, the range is {{range_tilt}} and the
gap is {{gap_tilt4}}, {{tilt_ratio}} times the gap at the normal.

:::figure figures/point-spacing.svg
Caption: Seen from above, the sensor sends rays at equal angles. The points on a wall {{d4}} away
lie four times as far apart as those on a wall {{d1}} away, and nothing is measured inside the
small circle round the sensor.

Draws: the angle {{step}}, the gaps {{gap1}} and {{gap4}} and the distances {{d1}} and {{d4}} are
the lesson's own numbers (the gap is $2\,d\tan\frac{\mathrm{step}}{2}$ on a wall facing the
sensor); the circle's radius {{blind}} is the maker's blind range. The ratio of the two gaps is the
ratio of the two distances; the step and the circle are drawn much larger than they are, so the
figure is schematic, not to scale.
:::

:::chart gap-distance
The gap between neighbouring points on a wall that faces the sensor, against the range to it (which
there is also the perpendicular distance): a straight line, since the angle between the points is
fixed.

Draws: the gap is $2\,d\tan(\mathrm{step}/2)$ with the angular step {{step}}; the marks are at the
distances {{d1}}, {{d4}} and the farthest range for a white target, {{range_max}}.
:::

## The blind range

Nearer than {{blind}} the sensor gives no distance. The gap there is small, so the step is not what
limits it; the maker gives no reason for the figure.

## What this lesson ignores

The turn is not perfectly steady and the measurements are not perfectly evenly spaced; the maker's
{{maker_step}} is a nominal figure. The gap away from the normal, whether from a tilted wall or an
off-axis beam, is given above for a flat wall only; a curved or rough surface has its own. The
sensor's own mounting, and the little the beam itself spreads, are not here.

## Sources

{{sources}}
