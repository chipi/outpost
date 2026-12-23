# How wrong, and in which direction

## Two errors with two causes

A point of a scan has an error along the beam and an error across it.

The **axial** error is along the beam, in the direction of the measured distance. It comes from the
timing of the echo and the way the sensor turns the time into a distance. The maker gives the range
accuracy as {{acc}} and does not say it grows with distance, so the lesson takes it as the same
at every distance. The timing it stands for is in the basic level.

The **radial** error, across the beam, comes from where the sensor was pointing. Which direction a
measurement belongs to is known only to within the angular step, and at a distance $d$ a step of
{{step}} is a gap of $2\,d\tan\frac{\mathrm{step}}{2}$. If the true direction of a measurement can
be anywhere within half a step of the one the sensor reports, the position along the wall is
uncertain by half the gap, which is

$$
\mathrm{radial} = d\tan\frac{\mathrm{step}}{2}
$$

At {{d1}} that is {{radial1}}, at {{d4}} it is {{radial4}}, and at {{range_max}} it is {{radial12}}.
This counts only the step. The maker gives no figure for how well the sensor knows its own angle, so
none is used.

## Where the two meet

The axial error does not change with distance and the radial one grows in a straight line with it.
They are equal at

$$
\mathrm{distance} = \frac{\mathrm{accuracy}}{\tan(\mathrm{step}/2)}
$$

which is {{cross}} with the maker's figures; there the radial error is {{radial_at_cross}}, the same
as the axial one. Nearer than that, the error of a point is mostly along the beam. Farther than that
it is mostly across it, and the points of a far wall are wrong about *where along the wall they
are* more than about how far away the wall is.

:::chart along-across
The two errors against the distance: across the beam it grows in proportion, along it it stays
the maker's figure. They are equal at one distance.

Draws: the error along the beam is the maker's accuracy {{acc}}; the error across it is
$d\tan(\mathrm{step}/2)$ with the step {{step}}; they meet at {{cross}}.
:::

## What the maker's accuracy is, and is not

The maker's page gives the accuracy as a plain figure, with no statement of how it was measured,
at what distance or on what surface. The lesson does not test it. Only an experiment on a wall at a
known distance can, and that is a later step of the Workshop.

## What this lesson ignores

Errors that depend on the surface (its colour, its angle to the beam), crosstalk and sunlight, a
sensor that moves while it turns, and the error of the sensor's own angle. The numbers are the
maker's nominal ones.

## Sources

{{sources}}
