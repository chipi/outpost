# Echo ranging: how a pulse measures distance

## Out and back

An ultrasonic ranger sends a short burst of sound and listens for its echo. The sound travels to the
object and back, so the path it covers is the distance times {{k}}, and the distance is half of what
the sound travelled: $\mathrm{distance} = \frac{c\,t}{2}$. Turned around, the time of one echo from
a given distance is

$$
t = \frac{2\,\mathrm{distance}}{c}
$$

where $c$ is the speed of sound. The sensor cannot measure the distance directly; it measures the
time and the distance follows from $c$. Both LEGO ultrasonic sensors work this way: the NXT's page
says so in its own words (the sources below), and the EV3's page names the burst it sends.

:::figure figures/out-and-back.svg
Caption: The sound goes to the target and comes back, so the path it covers is twice the distance,
and the time $t$ of the echo gives the distance as $c\,t/2$.

Draws: no numbers; the two arrows are the out and the back path, drawn offset only so that both
can be seen. It is a sketch of the relation $t = 2\,\mathrm{distance}/c$, not to scale.
:::

:::chart echo-time
The time of an echo against the distance, for the speed of sound at two temperatures: a straight
line, steeper where the air is cooler.

Draws: the line is $t = 2\,\mathrm{distance}/c$; the factor {{k}}, the speed of sound {{c}} at 20
degrees Celsius and {{c40}} at 40 are the lesson's inputs; the mark is the farthest echo {{t}}.
:::

## The speed of sound changes with the air

$c$ is not a property of the sensor, it is a property of the air. This lesson uses two values, each
read from a source: {{c}} in air at 20 degrees Celsius, and {{c40}} in air at 40 degrees Celsius.
Warmer air carries sound faster, here by {{shift}}.

One echo from the farthest distance the maker gives, {{range_max}}, takes {{t}} in the cooler air
and {{t40}} in the warmer. The distance is the same, the time is not, and a sensor that turns time
into distance has to use some speed of sound for it: the uncertainty level shows what that costs.

<!-- only: ev3-us -->
## The farthest echo, against the maker's rate

The maker also says that at that range a new value comes about every {{update}}. The Workshop
compares that with the round trip beside the fact on the sensor's page, and says whether the two
agree to the figures the maker gives. The echo itself takes less than the interval, and the
maker does not say what fills the rest.
<!-- end -->

<!-- only: nxt-us -->
## The farthest echo, and what the page does not say

LEGO's page for the NXT sensor gives its range, {{range_max}}, and its precision, but no time
between new values. So this lesson computes the round trip and has nothing of the maker's to set
it against.
<!-- end -->

## What comes next

The geometry level treats the beam as a cone and asks what a narrow post or a tilted wall does to
the reading. The uncertainty level takes the maker's error figures, the temperature, soft and
angled targets, the minimum range and two sensors in one room.

## Sources

{{sources}}
