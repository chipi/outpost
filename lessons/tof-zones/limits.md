# Limits: how wrong, and why

<!-- only: tof -->
## The maker's accuracy

Close to the sensor the maker gives the accuracy as a distance: {{acc_near}} in 8x8 mode, for a
white target in the nearest band of distances. Farther, over the rest of the range, it gives it as a
share of the distance: {{acc_far}}. At the maker's farthest distance, {{range_max}}, that share is
{{err_far}}. The maker bases these on a band of 2.7 sigma, and adds that a real assembly should
allow a little more for the mounting (the tables, in the sources below).

The depth error and the zone's size are two different blurs. At the same farthest distance a zone
looks at {{foot_max}} across on average. Set that beside the depth error just above: the one is
sideways, the other along the line of sight, and no accuracy figure for the distance tells how well
an edge is placed.

## Ambient light

The sensor's own light competes with the light of the room and of the sun. In the maker's table
for 8x8 mode, the typical range for a white target in the dark is {{range_white_dark}}; with the
maker's ambient condition, 5 kLux, it is {{range_white_amb}}. 5 kLux is bright overcast daylight,
or a place by a window, not direct sun, which is tens of kLux, up to about 100. The sensor keeps
{{keep_amb}} of its dark range under that light. The maker's headline range, in the dark and for a
good target, is not the range of a sunlit room.

## Dark targets

A dark target sends back less of the light. For a grey target of low reflectance, in the dark, the
maker's typical range is {{range_gray_dark}}, against {{range_white_dark}} for the white one: it
keeps {{keep_dark}}. The datasheet gives three grey levels only. It also says the sensor measures an
absolute distance regardless of the target's colour and reflectance; its own tables show that the
range still depends on it. It gives no figure for a black target, or for a shiny one such as a
mirror or glass, which sends the light away from the sensor instead of back. The lesson states no
figure for them.

## More than one surface

Light that bounces off one surface and then another comes back later than the direct light and is
read as a farther target. The maker says that the sensor detects more than one target in a zone, and
that its histograms and compensation reduce the crosstalk of a cover glass placed in front of it.
The datasheet pages read give no figure for reflections between surfaces in the scene, so the lesson
gives none. A zone that sees a corner, or a target in front of a wall, can return the mixed light of
both.

## The nearest and the field of view

The maker's nearest distance is {{range_min}}, and closer targets are not within its specification.
The maker also says the detection volume itself depends on the environment, the target's distance
and reflectance, the ambient light, the resolution and the settings: the field of view of a zone is
what was measured in the maker's stated conditions, not a constant of the sensor.
<!-- end -->

<!-- only: iphone15pro -->
## The phone's limits

If the phone's LiDAR times light, as the lesson infers (Apple's pages do not say so), the same
physics applies as to any LiDAR that does: a dark or shiny target, sunlight and light that bounces
between surfaces can all change what it reports, and a zone or a pixel that covers two surfaces can
mix them. Apple's page for the iPhone 15 Pro states none of the phone's limits: no range, no
accuracy, no behaviour in light. They are therefore not known from the maker, and the lesson gives
no figure for them.

The Workshop does not guess them. They are found by measurement: the phone's depth stream against a
tape, on a matte target and on a dark one, indoors and in daylight. Until that is done and recorded,
the phone's page holds no such fact.
<!-- end -->

## Sources

{{sources}}
