# Uncertainty: colour, material, light, and the beacon

## The same distance, a different reading

LEGO says the value "will depend on the color and material of the object in front of the sensor, and
other factors", and in the example that stops a robot before a wall it adds: "The distance that the
robot stops before reaching an object will depend a lot on the color of the object. This is because
light colored objects reflect (infrared) light better than dark objects."

In the model of the geometry level the level is proportional to reflectance over distance squared.
LEGO gives no reflectance for any colour or material, so the lesson assumes a light surface at
{{rho_light}} and a dark one at {{rho_dark}}. The dark surface returns {{keep}} of the light
surface's level at the same distance. For the two to read the same, the dark one must be nearer:
where the light one is at {{d_ref}}, the dark one must be at {{dark_d}}, which is {{reach}} of the
distance.

So a program that stops at a fixed reading stops at a different distance for a different surface.
The reading is not a distance. This is the same finding as LEGO's, with a number from the lesson's
model.

## Light that is not the sensor's

LEGO's Help page says that "Sunlight can also interfere with the infrared signals, although normal
room light should not affect it." The pages read give no figure for how much, and the lesson gives
none.

## Beacon mode is a different thing

The same sensor has a beacon mode. It listens for a separate, remote infrared beacon, which sends
its own signal continuously, and gives the beacon's Proximity and Heading. LEGO's kit says the
sensor "determines the relative distance by evaluating the amplitude of the received IR and the
angle by evaluating the difference in amplitude between the two turned IR receivers". So the
beacon's distance is also a level, now of a signal sent from the beacon, not of a reflection, and
the object between them does not matter except as something that blocks the light.

LEGO's Help page says the Proximity of Beacon mode is "only for detecting proximity to the IR
Beacon", and that the values of Proximity and Heading "do not correspond directly to specific
distances and angles". A reading of 100 in beacon mode likewise means the beacon is not detected.

## What the check on the sensor's page says

The blind range, {{blind}}, implies a round trip of the light that the Workshop shows beside the
fact as what the figure implies. Over such a short distance it is far shorter than a nanosecond,
which is one more reason to read the sensor as one that reports a level. The Workshop does not judge
LEGO's figure.

## What this lesson ignores

The sensor's temperature, its supply, the spread between one unit and another, and the shape of the
burst. LEGO gives no figure for any of them in the pages read.

## Sources

{{sources}}
