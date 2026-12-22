# Echo ranging: how a pulse measures distance

## Out and back

An ultrasonic ranger sends a short burst of sound and listens for its echo. The sound travels to
the object and back, so the path it covers is the distance times {{k}}, and the distance is half of
what the sound travelled: `distance = c * t / 2`. Turned around, the time of one echo from a given
distance is

`t = 2 * distance / c`

where `c` is the speed of sound. Here it is {{c}}, the speed of sound in air at 20 degrees
Celsius; it changes with the air's temperature, and the lesson does not correct for that.

## The farthest echo

On this sensor's page the maker gives the farthest distance it reads as {{range_max}}. One echo
from that distance takes {{t}}. The maker also says that at that range a new value comes about
every {{update}}. The Workshop compares the two beside that fact on the sensor's page and says
whether they agree to the figures the maker gives.

## What this lesson ignores

The beam's width, echoes from more than one object, the burst's own length, and the sensor's
blind range are not in these equations. This is the first part of the ultrasonic lesson, written
so that the page's physics check has a lesson to stand in.

## Sources

{{sources}}
