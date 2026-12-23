# Zones: a grid of distances

<!-- only: tof -->
## One distance for each cell

The sensor does not give one distance. It divides its view into a grid of zones and measures one
distance for each. In its 8x8 mode the datasheet counts {{zones}}, that is {{per_side}} zones along
each side, and numbers them along a row first, then the next row (the zone mapping, in the sources
below). The same sensor has a 4x4 mode with fewer, larger zones.

The maker gives the detection volume, the part of the scene in which a target is found and measured,
as {{fov}} wide, and the same high. The view is a square pyramid: its width grows in proportion to
the distance, and each zone sees one cell of it. One zone therefore covers an angle of {{step}}, the
field of view divided by the zones along a side, and at distance $d$ it covers a patch of the scene

$$
\mathrm{footprint} = \frac{2\,d\tan(\mathrm{fov}/2)}{\mathrm{zones\ per\ side}}
$$

At {{d1}} a zone's patch is {{foot1}} across. At {{d3}} it is {{foot3}}: three times the distance,
three times the patch. At the farthest distance the maker gives, {{range_max}}, one zone looks at
{{foot_max}}. This is what a zone "sees": not a point, but a square that gets larger as the target
gets farther.

:::figure figures/zone-footprints.svg
Caption: Side view of the view's wedge, cut into the zones of one side. At the far distance each
zone's patch is as many times wider as the distance is larger.

Draws: the wedge's angle {{fov}} is the maker's detection volume; the patches {{foot1}} at {{d1}}
and {{foot3}} at {{d3}} follow the formula above, and the cells along a side, {{per_side}}, are the
8x8 mode's. The distances are drawn in the ratio of the assumed {{d1}} and {{d3}}, one to three,
so the patches' widths are in that ratio; the wedge's angle is schematic.
:::

:::chart footprint-distance
The patch one zone covers against the distance: a straight line, as the wedge widens.

Draws: the line is the lesson's footprint formula with the field of view {{fov}} and {{per_side}}
zones a side; the marks are at {{d1}}, {{d3}} and the farthest range {{range_max}}.
:::

## Why a small object blurs

A zone reports a distance for the whole of its patch. An object {{obj}} across, at {{d1}}, fills
only {{fill}} of the area of one zone, taking it as a square. The rest of the zone sees whatever is
behind the object, and the light from both comes back to the same zone. The maker says the sensor
can detect more than one target in a zone, but the datasheet pages read for this lesson do not say
which of them a host should trust, and the lesson does not model it. What the grid cannot do is
place the object inside the zone, or tell a small near object from a large far one by its position:
it is one cell of the picture, and the object's edge is blurred over it. Farther away the same
object fills a smaller share of the zone, and the blur grows.

:::chart fill-distance
How much of one zone a small object fills, against the distance: it falls with the square of
the distance, and an object that fills a zone completely stops filling it.

Draws: the object's width {{obj}} is the lesson's assumed input; the share is $\mathrm{obj}^2$ over
the footprint squared, at most the whole zone; the marks are at {{d1}} and {{d3}}.
:::

## Resolution against rate

The datasheet characterises the 8x8 mode at {{rate8}} and the 4x4 mode at {{rate4}}: a new grid
every {{period8}} in 8x8 and every {{period4}} in 4x4. More zones give a finer picture of the scene,
and the maker characterises the finer mode at the lower rate. The maker's page also names a higher
frame-rate capability, not tied to a mode in the lines this lesson quotes; the lesson uses the
characterised rates, because they are the ones the accuracy and range tables were measured at.
<!-- end -->

<!-- only: iphone15pro -->
## What Apple does not say

For the iPhone 15 Pro's LiDAR Scanner Apple's page gives no number of zones or points, no field of
view and no distance, so this lesson computes no footprint for it: a footprint needs a field of view
and a count, and the lesson will not borrow another sensor's. The phone's depth stream is a depth
image, and a reader that records it shows its own width and height; the angle each of its pixels
covers is not something the page tells.

## By measurement

The way to learn it is to measure it. Put a flat target square to the phone at known distances,
measured with a tape, record the depth stream and compare what the stream says with the tape. Then
move a small object into the view and see how much of the picture it takes, and how soon it
disappears into the background as it gets smaller. The Workshop's measurement of this is not built
yet; until it is, the page of the iPhone gives no figure for the LiDAR's error, and this lesson
gives none either.
<!-- end -->

<!-- only: tof -->
## What this lesson ignores

The sensor's own corrections, the way a zone's light is weighted across its patch (the field of
illumination is wider than the detection volume), and the lens's distortion are not in these
equations. The patch is a flat square seen square-on; a tilted target makes it longer.
<!-- end -->

## Sources

{{sources}}
