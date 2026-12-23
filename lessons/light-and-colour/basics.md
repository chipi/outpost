# Beginner: light that comes back

## An LED, a detector, and what returns

A reflected-light sensor has a small lamp and a light detector side by side. The lamp lights the
surface in front of it, some of that light bounces back, and the detector reads how much arrived.
The number it reports is **how much of the lamp's light came back**. It is not a distance. A white
surface far away and a grey surface close by can return the same amount, and the sensor cannot
tell the two apart from that one number.

The same detector can also be used with the lamp off. Then it reads the light that is already
there, from the room or the sun: the **ambient** light. A sensor that offers both is read in one
mode or the other, and the two numbers answer different questions: *how bright is it here* and
*how much of my own light does this surface send back*.

<!-- only: ev3-col -->
## The EV3 colour sensor: three modes

LEGO's hardware developer kit says the sensor works in three ways: as a light sensor measuring
reflected light, as one measuring ambient light, and as a colour sensor. In reflected mode it turns
on a red LED; in ambient mode it turns on a blue LED, only to show which mode it is in (the quotes
are in the sources below). In colour mode it reads the reflected light for red, green and blue and
for the backlight, and names the colour.

In reflected mode the value runs from 0 to {{full}}, where the top is "full light reflection". The
maker says the sensor can return new values at up to {{rate}}, one every {{period}}. To keep that
rate while cancelling the backlight, it turns its red LED off and measures, and on again,
{{backlight}} in all: one pair every {{backlight_period}}.

The maker says the receiver is most sensitive around {{peak}}, a figure of the receiver and not of
the lamp. It does not give the wavelength of the red LED, so the lesson does not say how well the
two match.
<!-- end -->

<!-- only: nxt-light -->
## The NXT light sensor

LEGO's product page says the sensor "enables your robot to distinguish between light and dark, as
well as determine the light intensity in a room or the light intensity of different colors" (the
sources below give the page). The page does not say which modes the sensor has. Telling light from
dark, and the intensity of different colours, are reflected-light jobs; the intensity in a room is
an ambient-light one.

The hardware kit's schematic of this sensor draws an LED labelled red, and a light-sensitive
transistor, labelled SFH309-4, with light arrows pointing at it. The kit lists the light sensor of
the NXT sets among the passive sensors, which the brick reads through its analog input, and says
they are sampled every {{ninterval}}. The brick's sampling rate for analog sensors is {{nrate}},
which is a sample every {{nperiod}}; the Workshop shows the two agree. The documents read do not
say whether the program can switch this sensor's LED off, so the lesson does not say how this
sensor is used for ambient light.
<!-- end -->

<!-- only: nxt-col -->
## The NXT colour sensor

LEGO's product page for this sensor says that the colour sensor "enables your robot to distinguish
not only between black and white, and also a range of bright and pastel colors". That is all the
page says about how it works. It gives no figure for the lamp, the detector, the number of colours,
the distance or the sampling rate, and the lesson gives none. What follows is physics that holds
for any reflected-light sensor, with numbers the lesson assumes and says so.
<!-- end -->

## What this lesson ignores

How the sensor's electronics turn light into the number it reports, and how its lamp and detector
are lined up inside the case. The numbers shown are the makers' nominal ones, or ones the lesson
assumes and labels; none is a measurement of a unit.

## Sources

{{sources}}
