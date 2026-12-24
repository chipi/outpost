# Zones: a grid of distances

<!-- only: tof -->
## One distance for each cell

The sensor does not give one distance. It divides its view into a grid of zones and measures one
distance for each. In its 8x8 mode the datasheet counts {{zones}}, that is {{per_side}} zones along
each side, and numbers them along a row first, then the next row (the zone mapping, in the sources
below). The same sensor has a 4x4 mode with fewer, larger zones.

The maker gives the detection volume, the part of the scene in which a target is found and
measured, as {{fov}} wide, and the same high. The view widens in proportion to the distance, and
each zone sees one cell of it. Each zone is one step of angle, {{step}}, the field of view divided
by the zones along a side. How wide the patch of a flat wall is that a zone sees at distance $d$
depends on how the zones map onto angle, and the datasheet does not publish how the zones map. Two
mappings bound it, and the lesson does not know which is the sensor's.

If the view is rectilinear, as a pinhole camera's, the wall is cut into equal squares and every
zone has the average patch

$$
\mathrm{average} = \frac{2\,d\tan(\mathrm{fov}/2)}{\mathrm{zones\ per\ side}}
$$

which is {{foot1}} at {{d1}}. If instead the zones are equal in angle (the equal-angle mapping),
the grid has an even number of zones along a side, so none is centred on the axis: the two
innermost zones each run from the axis out to one step, and the patch of the innermost zone is

$$
\mathrm{inner} = d\tan(\mathrm{step})
$$

and the outermost zone has $d\left(\tan\frac{\mathrm{fov}}{2} - \tan\left(\frac{\mathrm{fov}}{2} -
\mathrm{step}\right)\right)$. At {{d1}} the innermost patch is {{foot1_inner}} across and the
outermost zone's is {{foot1_edge}}. So at {{d1}} a zone's patch is between {{foot1_inner}} and
{{foot1_edge}} under either mapping, and the average over the side, {{foot1}}, lies between them.
These are two bounding cases, not a guarantee: the lens's distortion, which the datasheet does not
give, could put a zone's patch outside both. At {{d3}} the average is {{foot3}}: three times the
distance, three times the patch. At the farthest distance the maker gives, {{range_max}}, the
average is {{foot_max}}. This is what a zone "sees": not a point, but a patch that gets larger as
the target gets farther.

The maker's own two fields of view do not agree with each other. The datasheet's {{fov}} detection
volume is the one used here. Its 65 degree diagonal, for a rectilinear square view, would give
{{fov_implied}} along a side: {{fov_gap}} more than the {{fov}}. That calculation assumes the
rectilinear mapping, and so does the {{foot_wide}} widening used in the last sentence. The lesson
takes the diagonal of the equal-angle view as the field of view times the square root of two (the
two angles of a corner added in quadrature), which gives {{diag_equal}}; the rectilinear view gives
{{diag_rect}}. The maker's 65 degrees is nearer the equal-angle figure, a hint at the mapping and
not a proof of it. If the datasheet's diagonal is instead meant as the combined azimuth and
elevation, as angles about two axes, it is {{diag_azel}}, which is still nearer the equal-angle
figure than the rectilinear one, so the conclusion holds under either convention. The two fields
disagree, and the lesson cannot tell which describes a zone's edge, so, under the rectilinear
assumption, the footprints above are good to about {{foot_wide}} on that account alone: a view of
{{fov_implied}} would make every patch that much wider.

:::figure figures/zone-footprints.svg
Caption: Side view of the view's wedge, cut into the zones of one side. At the far distance each
zone's patch is as many times wider as the distance is larger. The patches are drawn equal, as the
rectilinear average; if the zones are equal in angle instead, the edge ones are wider and the inner
ones narrower.

Draws: the wedge's angle {{fov}} is the maker's detection volume; the average patches {{foot1}} at
{{d1}} and {{foot3}} at {{d3}} follow the rectilinear formula above, and the cells along a side, {{per_side}},
are the 8x8 mode's. The distances are drawn in the ratio of the assumed {{d1}} and {{d3}}, one to
three, so the patches' widths are in that ratio; the wedge's angle is schematic.
:::

:::chart footprint-distance
The average patch one zone covers against the distance: a straight line, as the wedge widens.

Draws: the line is the lesson's average footprint formula with the field of view {{fov}} and
{{per_side}} zones a side; the marks are at {{d1}}, {{d3}} and the farthest range {{range_max}}.
:::

## Why a small object blurs

A zone reports a distance for the whole of its patch. An object {{obj}} across, at {{d1}}, fills
only {{fill}} of the area of one zone, taking the average patch as a square. The rest of the zone
sees whatever is behind the object, and the light from both comes back to the same zone. The maker
says the sensor can detect more than one target in a zone, but the datasheet pages read for this
lesson do not say which of them a host should trust, and the lesson does not model it. What the
grid cannot do is place the object inside the zone, or tell a small near object from a large far
one by its position: it is one cell of the picture, and the object's edge is blurred over it.
Farther away the same object fills a smaller share of the zone, and the blur grows.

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
