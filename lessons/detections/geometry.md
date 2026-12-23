# A box in the image and in space

## How big a box is

A camera is, to a good first approximation, a pinhole: a point at the side $X$, the distance $Z$ in
front, lands $\frac{f\,X}{Z}$ pixels from the middle of the image. The **focal length in pixels**
$f$ comes from the image's width and the maker's horizontal field of view, {{hfov}} for the colour
camera:

$$
f = \frac{W}{2\tan(\mathrm{hfov}/2)}
$$

For a colour image {{W}} wide that is {{f}}. An object of width {{S}} then fills a box of width

$$
\mathrm{box} = \frac{f\,S}{Z}
$$

pixels: {{w1}} at {{Z1}}, {{w2}} at {{Z2}} and {{w4}} at {{Z4}}. Double the distance and the box
halves. At {{Z4}} the box is {{frac4}} of the image's width, which is already small.

:::figure figures/box-width.svg
Caption: The box of an object of a fixed width gets narrower as the distance grows, as one over the
distance: double the distance and the box halves.

Draws: the curve is $\mathrm{box} = f\,S/Z$; the distances {{Z1}}, {{Z2}} and {{Z4}} are the
lesson's assumed ones and the widths {{w1}}, {{w2}} and {{w4}} are its formulas. The horizontal
distances follow the distances and the heights follow the formula, up to the picture's scale.
:::

The box says how big the object looks, and nothing else. Two objects of different sizes can fill the
same box, at different distances.

## What the model sees

The network does not read the colour image. The camera shrinks it to the size the model was built
for, and the maker warns that a detection model "doesn't see your preview". For the model this lab
pins, the input is {{Wm}} wide, so a colour image {{W}} wide is shrunk by {{scale}}, and the box of
the object at {{Z4}} is {{wm4}} wide to the model. The boxes come back as fractions of what the
model saw, and so land on any image of the same view. The lab asks for a colour image with the same
shape as the model's input so that no crop is needed; that choice has not been run on a camera.

The maker gives no smallest box the model can find, so the lesson gives none. The pixels the model
has to work with are fewer than the ones the camera made.

## From a box to a distance, by size

Turn the formula around:

$$
Z = \frac{f\,S}{\mathrm{box}}
$$

A box {{w_read}} wide for an object {{S}} wide is at {{Z_box}}. This needs the object's real width.
The detector gives a class, not a size: a chair, a person and a box all come in many widths. So the
size of the box gives a distance only for an object whose size is known in advance.

## From a box to a distance, by depth

The camera has a second way, which needs no size. The depth image is lined up with the colour image,
so each pixel of a box has a depth. The camera takes the depth readings inside the box and combines
them into one number, by default the **median**: the value that half of the readings are below. The
box that is used is a scaled copy of the detector's.

The median follows whatever fills more than half of the box. For a compact object that is the
object. For a thin one, such as a pole, most of the box is the background behind it, and the median
is the background's distance; the maker warns of this for thin objects and for objects with holes.
The distance carries the depth image's own error, which is the subject of the stereo lesson.

## What this lesson ignores

Lens distortion (the pinhole is a first approximation), the unit's calibrated focal length, how the
colour image is cropped or scaled when it is asked for at this size, and a box that is cut by the
edge of the image.

## Sources

{{sources}}
