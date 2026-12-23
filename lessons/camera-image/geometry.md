# What a pixel covers

## How much of the scene one pixel sees

$f$ is the distance from the hole to the sensor in pixels, so at a distance $Z$ in front of the
camera one pixel covers $Z/f$ of the scene's width: metres per pixel. The lesson multiplies by one
pixel, {{one}}, to make that a length. It grows in proportion to the distance, and the numbers are
the camera's own.

<!-- only: oak, d435 -->
At {{d1}} one pixel covers {{foot1}}. At {{d2}} it covers {{foot2}}, and at {{d4}}, {{foot4}}.
<!-- end -->

<!-- only: iphone15pro -->
At {{d1}} one pixel covers {{foot1_p}}. At {{d2}} it covers {{foot2_p}}, and at {{d4}}, {{foot4_p}}.
These use the assumed shape and equivalent frame of the beginner level, so they are no better than
those two guesses.
<!-- end -->

<!-- only: oak, d435 -->
:::chart footprint-distance
What one pixel covers of the scene against the distance: a straight line, so a pixel covers
four times as much at four times the distance.

Draws: the line is $d/f$ for one pixel with the focal length {{f}} in pixels; the marks are at
{{d1}}, {{d2}} and {{d4}}.
:::
<!-- end -->

<!-- only: iphone15pro -->
:::chart footprint-distance-p
What one pixel covers of the scene against the distance: a straight line, so a pixel covers
four times as much at four times the distance.

Draws: the line is $d/f$ for one pixel with the phone's focal length {{f_p}} in pixels, which the
lesson derives from Apple's two numbers; the marks are at {{d1}}, {{d2}} and {{d4}}.
:::
<!-- end -->

## The field of view as a width

The field of view is an angle, and what it covers grows with distance. The width of the scene the
camera sees at a distance $Z$ is $2\,Z\tan(\mathrm{hfov}/2)$, which is $\frac{W\,Z}{f}$: the number
of pixels across times what each covers.

<!-- only: oak, d435 -->
At {{d1}} the camera sees {{scene1}} across, at {{d2}} {{scene2}} and at {{d4}} {{scene4}}.

The vertical angle follows from the horizontal one and the shape of the image: the image is {{H}}
tall for {{W}} wide, and the same focal length covers both, so
$\mathrm{vfov} = 2\arctan\!\Bigl(\tan\frac{\mathrm{hfov}}{2}\cdot\frac{H}{W}\Bigr)$. That gives
{{vfov_calc}}. The maker gives {{vfov}}; the Workshop shows the working beside the fact on the
sensor's page, and says whether the figure agrees to the figures the maker gives.
<!-- end -->

<!-- only: iphone15pro -->
At {{d1}} the camera sees {{scene1_p}} across, at {{d2}} {{scene2_p}} and at {{d4}} {{scene4_p}}.
Apple gives no field of view for this camera, so there is no maker's figure for the vertical
angle to be checked against, and the Workshop shows no check for it.
<!-- end -->

## How big an object is in the image

An object of width $S$ at distance $Z$ covers $\frac{f\,S}{Z}$ pixels across. The size on the sensor
is the same quantity in millimetres, which would need the size of a pixel; none of the three makers'
pages read for this lesson gives one, so the lesson counts pixels.

<!-- only: oak, d435 -->
An object {{obj}} wide covers {{size1}} across at {{d1}} and {{size4}} at {{d4}}.
<!-- end -->

<!-- only: iphone15pro -->
An object {{obj}} wide covers {{size1_p}} across at {{d1}} and {{size4_p}} at {{d4}}.
<!-- end -->

## Sources

{{sources}}
