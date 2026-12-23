# Beginner: how a camera forms an image

## A box with a hole

The simplest model of a camera is a dark box with a tiny hole, the pinhole. Every point of the
scene sends light along a straight line through the hole, and the line lands on one place of the
sensor behind it. The picture is turned upside down, and a real lens only gathers more light than
the hole would; the geometry is the same. The distance from the hole to the sensor is the **focal
length**, $f$.

A point of the scene that is $X$ to the side of the camera's axis and $Z$ in front of it lands at
$x = \frac{f\,X}{Z}$ from the middle of the image. Two things follow. Doubling the distance halves
the size in the image. And the image says where a point lies in the angle of the view, not how far
it is: a small near object and a large far one can make the same picture.

## The focal length in pixels

A sensor counts in pixels, so the focal length that matters is $f$ in pixels, not in millimetres.
The edge of the image is half a width, $W/2$, from the middle. A ray from the edge of the view makes
half the horizontal field of view, $\mathrm{hfov}/2$, with the axis, so
$\tan\frac{\mathrm{hfov}}{2} = \frac{W/2}{f}$:

$$
f = \frac{W}{2\tan(\mathrm{hfov}/2)}
$$

Both numbers come from the maker, and $f$ follows.

:::figure figures/pinhole-fov.svg
Caption: The pinhole seen from above. A scene point to the side of the axis lands on the sensor at
the opposite side, turned upside down. The two edge rays bound the field of view, and the sensor
reaches half its width to each side of the axis.

Draws: the field of view, the width and the focal length in pixels are the lesson's inputs and
formula, filled for the sensors that have them (the iPhone's page gives no such field of view or
width, so for it they stay as symbols). Schematic, not to scale: the point's place and the
proportions are illustrative.
:::

<!-- only: oak -->
## The OAK-D Lite's colour camera

Luxonis's datasheet gives the colour sensor's active pixels as {{W}} by {{H}}, and its field of
view, horizontal and vertical, on the product page: {{hfov}} and {{vfov}}. The focal length in
pixels is {{f}}. The datasheet and the page give no focal length in millimetres, so the lesson works
in pixels only.

The stream the Workshop shows may be smaller than the sensor's full size. A smaller stream with the
same view has a proportionally smaller $f$; this lesson uses the sensor's own pixel count.
<!-- end -->

<!-- only: d435 -->
## The D435f's colour camera

The RealSense datasheet gives the colour camera's field of view in Table 3-49: {{hfov}} horizontal
and {{vfov}} vertical, which can vary by about three degrees from one module to another. The largest
colour stream of its image-format table is {{W}} by {{H}}, so the focal length in pixels is {{f}}.
The datasheet gives no focal length in millimetres for this camera and no pixel size, so the lesson
works in pixels only.
<!-- end -->

<!-- only: iphone15pro -->
## The iPhone 15 Pro's main camera

Apple's page says "48MP Main: 24 mm". That is {{pixels}} pixels in all (the MP is millions of
them) and a focal length of {{focal}}. Apple does not publish the main camera's field of view, its
width and height in pixels or its sensor's size, so the focal length in pixels needs two
assumptions, and both are shown as such below.

First, the shape of the still. Apple's page does not say, and the lesson takes it as {{shape}},
width over height, which gives {{W_p}} by {{H_p}}. Second, what the 24 millimetres is measured
against. A focal length alone does not fix a field of view; it needs the size of the sensor. Phone
makers usually quote an equivalent focal length, the one a camera with a frame of 35 millimetre
film would need for the same view, and the usual convention is by the diagonal: the frame is 36 by
24 millimetres, a diagonal of {{diag}}. A 4:3 image with that diagonal is {{frame}} wide, and that
is the width the lesson uses. Apple's page does not say that its figure is an equivalent, so this
is an assumption. With it the horizontal field of view is {{hfov_p}} and the focal length in pixels
is {{f_p}}. Equivalence by the width of the 36 millimetre frame would give a wider field and a
shorter focal length in pixels, so the convention matters. If either assumption is wrong, so is
every number that follows for this camera.
<!-- end -->

## What this lesson ignores

Lens distortion, which bends straight lines near the edge of the view; the exact place on the
sensor where the axis lands, taken here as the middle; and any cropping or scaling the camera
applies before the image reaches the Workshop. The numbers are the makers' nominal ones, not a
measurement of any one unit.

## Sources

{{sources}}
