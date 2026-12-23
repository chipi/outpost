# Beginner: how a scanning lidar measures distance

## Light there and back

A lidar sends a short pulse of infrared light, and a detector waits for the pulse to come back from
whatever it hit. The light travels to the object and returns, so the path it covers is the distance
times {{k}}, and the distance is half of what the light travelled:

$$
\mathrm{distance} = \frac{c\,t}{2}
$$

Turned around, the time of one echo from a given distance is $t = \frac{2\,\mathrm{distance}}{c}$.
The speed of light $c$ is {{c}}, the value in vacuum; the lesson does not correct for the air the
light really crosses.

The maker calls the method **direct time of flight** (DTOF): the distance comes from the time of
the pulse's round trip. The page for this sensor gives the method as a fact; the lesson does not
test it.

## How short that time is

The farthest distance the maker gives is {{range_max}}, for a white target of {{refl_white}}
reflectivity; for a black target of {{refl_black}} reflectivity it gives {{range_black}}. One echo
from the white target's distance takes {{t_max}}. The nearest, the maker's **blind range**, is
{{blind}}, and an echo from there takes {{t_blind}}. The maker gives no reason for the blind range;
the lesson only notes how short that time is.

The maker's ranging resolution is {{res}}. To tell two distances that differ by that much, the
sensor must tell two echo times apart that differ by {{t_res}}. The range accuracy the maker gives
is {{acc}}, which is a time of {{t_acc}}. The Workshop shows the first of these beside the maker's
fact on the sensor's page, as an implication and not as a verdict.

## Many pulses in one turn

One distance is not a scan. The sensor turns, and sends a pulse many times each turn. The maker
gives {{rate}} as the number of measurements each second, so one measurement is made every
{{gap_sample}}. An echo from the farthest distance is back long before the next pulse is sent, so
the round trip is not what limits how many points the sensor can make.

## What this lesson ignores

The air's effect on light, the pulse's own length and shape, the surface the light hits, and any
echo that is not the first. The numbers are the maker's nominal ones, not a measurement of any one
unit.

## Sources

{{sources}}
