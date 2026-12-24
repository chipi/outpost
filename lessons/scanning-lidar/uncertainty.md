# How wrong, and what can hide

## Two directions, two different questions

A point of a scan has a direction along the beam and a direction across it. The lesson keeps them
apart, because the maker's figures answer different questions about each.

**Along the beam** (the range) is the direction of the measured distance. The error there comes
from the timing of the echo and the way the sensor turns the time into a distance. The maker gives
the range accuracy as ±{{acc}} and does not say it grows with distance, so the lesson takes it as
the same at every distance. The timing it stands for is in the basic level.

**Across the beam** (transverse) is the direction along a wall that faces the sensor. A spinning
lidar reports an angle with each point, and the point's place across the beam follows from that
angle and the range. The maker gives no error for that angle, so the across-beam position error is
**not given**, and the lesson uses none.

What the maker's step does give is the **spacing between samples**. At a distance $d$ a step of
{{step}} puts neighbouring points $2\,d\tan\frac{\mathrm{step}}{2}$ apart. That is not an error in
where a point is: a point is where it is reported. It is what the scan leaves out between the
points. A thing that lies between two neighbouring samples is not measured at all, and the farthest
it can lie from the nearer of the two is half the spacing:

$$
\mathrm{half\ spacing} = d\tan\frac{\mathrm{step}}{2}
$$

A feature narrower than the spacing can hide between two points; half the spacing is how far it
can lie from the nearer sample. At {{d1}} it is {{half1}}, at {{d4}} it is {{half4}}, and at
{{range_max}} (the maker's farthest distance, for a white target) it is {{half12}}. The formula is
for a wall facing the sensor; on a tilted wall the spacing is wider (geometry level).

## Where the two compare

The range accuracy does not change with distance and the half spacing grows in a straight line with
it. They are equal at

$$
\mathrm{distance} = \frac{\mathrm{accuracy}}{\tan(\mathrm{step}/2)}
$$

which is {{cross}} with the maker's figures; there half the spacing is {{half_at_cross}}, the same
number as the accuracy by construction. Beyond {{cross}}, half the spacing between samples exceeds
the maker's ±{{acc}} range accuracy: how far a feature can lie from the nearer sample is more than
what the scan gets wrong in range. This compares two different quantities (a bound on what can
hide and an accuracy), so it is not a crossing of two errors. Nearer than {{cross}}, a wall's
range is the coarser information; farther, the spacing along the wall is.

:::chart along-across
Half the spacing between samples against the distance, and the maker's range accuracy, which does
not depend on it. They are equal at one distance.

Draws: the range accuracy is the maker's {{acc}}; half the spacing is
$d\tan(\mathrm{step}/2)$ with the step {{step}}; they are equal at {{cross}}.
:::

## What the maker's accuracy is, and is not

The maker's page gives the accuracy as a plain figure, with no statement of how it was measured,
at what distance or on what surface. The lesson does not test it. Only an experiment on a wall at a
known distance can, and that is a later step of the Workshop.

## What this lesson ignores

Errors that depend on the surface (its colour, its angle to the beam), crosstalk and sunlight, a
sensor that moves while it turns, and the error of the sensor's own angle, which the maker does not
give. The numbers are the maker's nominal ones.

## Sources

{{sources}}
