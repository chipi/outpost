# Beginner: how two cameras measure depth

## Two eyes, one object

Stereo vision finds the same feature in two rectified images, one from the left camera and one
from the right. The horizontal difference in its position is the **disparity**,
`d = uL - uR`. A nearby object has a large disparity; a distant one has a small disparity. The
**baseline** `B` is the separation between the two optical centres. On this sensor's page the
maker gives it as {{B}}, a nominal value read from the maker's own page.

## Focal length in pixels

The physical focal length is a length in millimetres: in the pinhole model, the distance from the
optical centre to the image plane. Dividing it by the width of one pixel expresses it in pixel
units: `f_px = f_mm / pitch_mm`. It is an imaginary ruler, not a row of pixels inside the lens. A
larger focal length in pixels means a larger image displacement for the same viewing angle, and
doubling the image resolution at the same field of view doubles `f` in pixels without changing the
lens.

The maker does not give `f` in pixels. It gives a horizontal field of view for the stereo
images, {{hfov}}; the quote in the sources below says which camera or mode it describes. Half of
that angle and half of the image width `W` form a right triangle: `tan(hfov / 2) = (W / 2) / f`,
so

`f = W / (2 * tan(hfov / 2))`

For an image {{W}} wide that is {{f}}. This is a nominal value: the true calibrated focal length of
one unit differs a little, and the lesson does not measure a unit.

## Depth from disparity

The stereo equation is

`Z = f * B / d`

and rearranged, `d = f * B / Z`. Doubling the depth halves the disparity: the curve of disparity
against depth falls fast near the sensor and flattens far away.

Take an object at {{Z}}. With the baseline and focal length above, the disparity is
`d = f * B / Z`, which is {{d}}. As a check, a point on the centre line of a symmetric stereo frame
appears at `uL = {{uL}}` and `uR = {{uR}}`. Subtracting gives the disparity, and
`Z = f * B / (uL - uR)` gives back {{Z_back}}.

Turned round, a disparity of {{d_example}} is a depth of {{Z_example}}, `Z = f * B / d`.

## What this lesson ignores

Lens distortion, the device's rectification, and the fact that a sensor may align its depth image
to the colour camera are not part of these equations. The disparity of one pixel is therefore a
number the lesson derives, not one the device reports. The numbers here are nominal and
illustrative, not a measurement of any individual camera.

## Sources

{{sources}}
