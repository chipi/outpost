# How wrong, and why

## The maker's error figures

<!-- only: ev3-us -->
The maker gives the EV3 sensor an accuracy of {{acc}} and a reading with a resolution of {{res}}.
LEGO's sentence ("a 0.1 resolution and an accuracy of 1 cm") gives no unit for the 0.1; the lesson
reads it as centimetres, which is an inference and not LEGO's word. The two are different things.
The resolution is the step between one value the sensor can report and the next; the accuracy is
how far a value can be from the truth. Absolute readings are good to about {{acc}}. The step of
{{res}} lets a small change between two readings show, but not accurately: the accuracy is
{{acc_steps}} times coarser than the step, so the last digit is shown but not to be trusted as a
distance. Across the range up to {{range_max}} there are {{steps}} steps of that size.

In time, a step of the resolution is a difference of {{t_res}} in the round trip, and the accuracy
is {{t_acc}}. The Workshop shows these two as what the facts imply, and judges nothing.
<!-- end -->

<!-- only: nxt-us -->
LEGO's page gives the NXT sensor a precision of plus or minus {{acc}}. In time, that is a
difference of {{t_acc}} in the round trip. The page gives no resolution, so the lesson says
nothing about the step between reported values.
<!-- end -->

## The temperature

A sensor turns the time of the echo into a distance with a speed of sound. LEGO does not publish
which speed the sensors use, or whether they measure the air's temperature and correct for it. To
show the size of the effect this lesson assumes the sensor divides by {{c_set}}, the speed at 20
degrees Celsius, and asks what it reads in air at 40 degrees Celsius, where the sound is
{{shift}} faster. The echo from a target that is really {{range_max}} away returns sooner, and
the sensor reads {{read40}}: {{err40}} too near. That is more than the maker's error figure,
so if the sensor does not correct for the temperature, a warm room moves the readings further than
the sensor's own error does. If it does correct, the effect is not there; the pages read for this
lesson do not say.

:::chart temperature-error
How far too near a sensor reads when the air is warmer than the speed it divides by: the error
grows in proportion to the distance.

Draws: the sensor divides by the assumed speed {{c_set}} while the sound travels at {{c40}}; the
mark is the error {{err40}} at the farthest range {{range_max}}. :::

## Soft, angled and small targets

The size of an echo depends on the target. LEGO's own words are quoted in the sources below: hard
surfaces that reflect sound well work best; cloth and other soft things may absorb the sound and
not be detected; rounded and angled surfaces are harder; and the NXT page adds that large,
hard objects read best and that thin or small ones can be difficult. A flat surface turned from
square sends the sound away like a mirror instead of back to the sensor, which is the other
half of the wall at an angle of the geometry level. None of these pages gives a number: how much
less sound a cloth returns, or at what angle a surface is no longer seen, is not published.

## The nearest distance

<!-- only: ev3-us -->
The EV3 help page says the sensor cannot detect objects closer than about {{minr}}. The round trip
from that distance is {{t_min}}. The sensor sends a burst of {{pulses}} pulses at {{carrier}},
which lasts {{burst}}, longer than that round trip. So an echo from the minimum distance comes
back before the burst has finished, and the burst's length alone does not make the sensor blind
to it: LEGO does not say what sets the minimum range, and the lesson does not guess. The
Workshop shows the round trip as what the fact implies.
<!-- end -->

<!-- only: nxt-us -->
LEGO's page for the NXT sensor gives its range as starting at zero and gives no minimum
distance, so the lesson has no figure for the nearest thing it can read. The EV3 sensor's help
page gives one for the EV3 sensor, and it is not carried over.
<!-- end -->

## Two sensors in one room

LEGO says it of the NXT sensor in plain words: two or more ultrasonic sensors in the same room
may interrupt each other's readings. A sensor listens for sound at its own frequency, so another
sensor's burst can be mistaken for an echo.

<!-- only: ev3-us -->
The EV3 sensor has a mode for exactly this: a listen mode, in which it sends nothing and reports
whether it hears another ultrasonic sensor.
<!-- end -->

Take two sensors facing each other, {{apart}} apart. A burst goes one way, so it takes
$\mathrm{apart}/c$ to arrive, while an echo goes out and back, so an echo from a target at the
distance $x$ takes $2\,x/c$. If the other sensor fired at the same moment, its burst looks like an
echo from $\mathrm{apart}/2$: {{fake}}, half the real distance. The lesson assumes the two fire
together, because LEGO does not publish the sensors' rhythm; sensors that do not fire together give
readings that come and go.

## What this lesson ignores

How loud the echo is, which decides what is seen; echoes that bounce twice; the air's moisture
and draughts; the way the sent sound is spread; and the sensor's own electronics. The numbers are
the maker's nominal ones, and the assumed ones say so.

## Sources

{{sources}}
