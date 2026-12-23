# How wrong, and why

## The derivative, one step at a time

Treat $f$ and $B$ as constants and write $Z = \frac{f\,B}{d}$ as $Z = f\,B\,d^{-1}$. The power rule
says the derivative of $d^{n}$ is $n\,d^{\,n-1}$; with $n = -1$ the derivative of $d^{-1}$ is
$-d^{-2}$. Therefore

$$
\frac{\mathrm{d}Z}{\mathrm{d}d} = -\frac{f\,B}{d^{2}}
$$

At the disparity of {{d}} this changes depth by {{slope}} for every {{dd1}} of disparity error.
The negative sign means that a larger disparity gives a smaller depth.

The derivative is the limit of the ratio $\frac{\Delta Z}{\Delta d}$ as the change in $d$ goes to
zero. For a small error, $\Delta Z$ is about $\frac{\mathrm{d}Z}{\mathrm{d}d}\,\Delta d$, and the
size of the error is

$$
|\Delta Z| = \frac{f\,B\,|\Delta d|}{d^{2}}
$$

## Substitute depth for disparity

From $Z = \frac{f\,B}{d}$, multiply by $d$ to get $Z\,d = f\,B$, and divide by $Z$ to get
$d = \frac{f\,B}{Z}$. Squaring gives $d^{2} = \frac{f^{2}B^{2}}{Z^{2}}$. Put that into the error:

$$
|\Delta Z| = \frac{f\,B}{f^{2}B^{2}/Z^{2}}\,|\Delta d| = \frac{Z^{2}\,|\Delta d|}{f\,B}
$$

This is the stereo uncertainty equation. The error grows with the **square** of the distance.

For a disparity error of {{dd}} the error is {{dZ}} at {{Z}}, {{dZ2}} at {{Z2}}, {{dZ4}} at {{Z4}}
and {{dZ8}} at {{Z8}}. Doubling the distance multiplies the error by {{grow}}.

:::chart error-depth
The depth error against the depth for two disparity errors: it grows with the square of the
depth, so a point at twice the depth has four times the error.

Draws: the curves are $|\Delta Z| = Z^{2}|\Delta d|/(f\,B)$ with the focal length {{f}} and the
baseline {{B}}, for the assumed errors {{dd}} and {{dd1}}; the last point is the error {{dZ8}} at
{{Z8}}.
:::

## When the approximation stops holding

The derivative is exact only for a vanishing error. With a whole-pixel error of {{dd1}} at
{{Z}}, the exact depth is {{Z_plus}} when the disparity is larger by that error and {{Z_minus}}
when it is smaller by that error. The tangent predicted {{slope}} each way, so the exact errors
are asymmetric, and at long range with a whole-pixel error the approximation is much less
accurate.

:::chart tangent
The exact depth against the disparity near the one metre example, its tangent and the step a
whole pixel of error makes.

Draws: the example disparity {{d}} and its depth {{Z}} are the lesson's formula and input; the
tangent has the slope {{slope}} per {{dd1}}; the dotted step ends at the exact depth {{Z_plus}}.
:::

<!-- only: oak -->
## What the maker says, as an implication

The maker's page states a depth error below {{maker_pct}} for distances below {{Z_limit}}. Put in
the error law, an error of {{maker_pct}} of the distance at {{Z_limit}} needs a disparity error of

$$
\Delta d = \frac{p\,f\,B}{Z_{\max}}
$$

where $p$ is the maker's figure and $Z_{\max}$ the distance it holds to. That is {{dd_maker}}, about
a sixth of a pixel. This is an implication, not a verdict: the maker's figure holds only if the
matching error is no larger than that and nothing else adds error, and the lesson does not test the
maker's claim.
<!-- end -->

## What subpixel does not guarantee

Subpixel matching reduces $\Delta d$, but it is not a guarantee of actual accuracy.
Calibration, texture, occlusion and wrong matches also matter, and none of them are in the
equation.

## Sources

{{sources}}
