# Beginner: a burst of infrared and the level that comes back

## What the sensor does

In its proximity mode the sensor sends out a burst of infrared light and listens for what an object
in front of it gives back. LEGO's Hardware Developer Kit says it plainly: the sensor "sends out an
IR burst at different levels. Following the burst the sensor evaluates the reflected level of IR and
translates this into a relative distance" (the sources below have the page). The part that sends and
the part that receives are on LEGO's schematic as two lines, `IRTX` and `IRRX`; the pages read give
no more about the parts.

The number it reports comes from how much light came back, a level. It does not come from how long
the light took. LEGO's own words call the result a "relative distance", and its Help page adds that
the Proximity value "does not correspond directly to a specific distance".

## Why a level, not a time

Light is fast. A round trip of the light to an object and back covers the distance times {{k}}, so
over an assumed {{d_t}} it takes

$$
t = \frac{2\,\mathrm{distance}}{c}
$$

which, with $c$ the speed of light, {{c}}, is {{t_rt}}. A sensor that timed such a trip would need a
clock far finer than a nanosecond to tell centimetres apart, and the time-of-flight lessons show
sensors that are built that way. LEGO describes this sensor as one that "evaluates the reflected
level of IR", so the lesson takes it at its word: the reading is a measure of intensity.

LEGO's figure of the sensor's relative sensitivity peaks near {{peak}}: that is the wavelength the
receiver is most sensitive to. LEGO does not state the wavelength of the emitter, so the lesson
does not say how well the two match. {{peak}} is beyond visible red light, so light of that
wavelength cannot be seen by eye.

## The scale of the reading

The reading goes from 0, which LEGO says means very close, to {{far}}, which means far away. It is
also the value the sensor gives when it sees nothing at all: LEGO's Help page says Proximity "will
be 100 if the beacon or object is not detected at all". A reading of 100 therefore says "far or
absent", and it cannot tell the two apart. The scale has no unit.

Readings arrive every {{interval}}, which is {{rate}}, as LEGO's kit states for this mode.

## What this lesson ignores

How the sensor chooses its burst levels, how it turns a level into the number from 0 to 100, and the
part numbers on the schematic. The lesson does not take them from any outside source. The numbers
are LEGO's nominal ones or are marked as assumed.

## Sources

{{sources}}
