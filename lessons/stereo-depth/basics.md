# Beginner: how two cameras measure depth

## Two eyes, one object

Stereo vision finds the same feature in two rectified images, one from the left camera and one
from the right. The horizontal difference in its position is the **disparity**,
$d = u_L - u_R$. A nearby object has a large disparity; a distant one has a small disparity. The
**baseline** $B$ is the separation between the two optical centres. On this sensor's page the
maker gives it as {{B}}, a nominal value read from the maker's own page.

:::figure figures/stereo-geometry.svg
Caption: The two cameras a baseline $B$ apart see the same point at depth $Z$; the point lands at
$u_L$ in the left image and $u_R$ in the right, and the disparity $d$ is their difference.

Draws: the baseline {{B}} is the lesson's input; the focal length {{f}}, the depth {{Z}} and the
disparity {{d}} are the lesson's formulas and inputs. The sizes are schematic, not to scale.
:::

:::chart stereo-plot
The same geometry as a plot: the two cameras sit half a baseline either side of the axis and the
object is straight ahead. It is not to scale: the two axes have different scales.

Draws: the baseline {{B}} (the sensor page's fact) and the depth {{Z}} (the lesson's input) are
drawn on their own axes, which do not have the same pixels per unit, so the triangle is much wider
for its depth than the real one; the baseline is far smaller than the depth.
:::

## Focal length in pixels

The physical focal length is a length in millimetres: in the pinhole model, the distance from the
optical centre to the image plane. Dividing it by the width of one pixel expresses it in pixel
units: $f_{\mathrm{px}} = \frac{f_{\mathrm{mm}}}{\mathrm{pitch}_{\mathrm{mm}}}$. It is an imaginary
ruler, not a row of pixels inside the lens. A larger focal length in pixels means a larger image
displacement for the same viewing angle, and doubling the image resolution at the same field of view
doubles $f$ in pixels without changing the lens.

The maker does not give $f$ in pixels. It gives a horizontal field of view for the stereo
images, {{hfov}}; the quote in the sources below says which camera or mode it describes. Half of
that angle and half of the image width $W$ form a right triangle:

$$
\tan\frac{\mathrm{hfov}}{2} = \frac{W/2}{f}
$$

so

$$
f = \frac{W}{2\tan(\mathrm{hfov}/2)}
$$

:::chart half-fov
The half field of view as a triangle on a virtual image plane: the focal length along the axis and
half the image width across it.

Draws: the focal length {{f}} (a formula), the image width {{W}} (an assumed input) and the
field of view {{hfov}} (the sensor page's fact) set the half angle, which the plot prints. The chart
draws both axes with the same number of pixels per unit (equal aspect), so the angle drawn is the
true one.
:::

For an image {{W}} wide that is {{f}}. This is a nominal value: the true calibrated focal length of
one unit differs a little, and the lesson does not measure a unit.

## Depth from disparity

The stereo equation is

$$
Z = \frac{f\,B}{d}
$$

and rearranged, $d = \frac{f\,B}{Z}$. Doubling the depth halves the disparity: the curve of
disparity against depth falls fast near the sensor and flattens far away.

:::chart disparity-depth
Top: the disparity against the depth, the curve of $d = f\,B/Z$. Middle: how much disparity a
further tenth of a metre of depth costs. Bottom: that loss as a share of the disparity.

Draws: the curve is the lesson's formula with the focal length {{f}} and the baseline {{B}};
the marks are at the depths {{Z}}, {{Z2}}, {{Z4}} and {{Z8}}. The step of a tenth of a metre is
the chart's own. Far away a whole tenth of a metre moves the disparity by a small fraction of
a pixel, so a matching error of a fraction of a pixel is a large error in depth.
:::

Take an object at {{Z}}. With the baseline and focal length above, the disparity is
$d = \frac{f\,B}{Z}$, which is {{d}}. As a check, a point on the centre line of a symmetric stereo
frame appears at $u_L$ = {{uL}} and $u_R$ = {{uR}}. Subtracting gives the disparity, and
$Z = \frac{f\,B}{u_L - u_R}$ gives back {{Z_back}}.

Turned round, a disparity of {{d_example}} is a depth of {{Z_example}}, $Z = \frac{f\,B}{d}$.

## What this lesson ignores

Lens distortion, the device's rectification, and the fact that a sensor may align its depth image
to the colour camera are not part of these equations. The disparity of one pixel is therefore a
number the lesson derives, not one the device reports. The numbers here are nominal and
illustrative, not a measurement of any individual camera.

## Sources

{{sources}}
