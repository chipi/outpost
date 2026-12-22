# How wrong, and why

## The derivative, one step at a time

Treat `f` and `B` as constants and write `Z = f * B / d` as `Z = f * B * d^-1`. The power rule says
the derivative of `d^n` is `n * d^(n-1)`; with `n = -1` the derivative of `d^-1` is `-d^-2`.
Therefore

`dZ/dd = -f * B / d^2`

At the disparity of {{d}} this changes depth by {{slope}} for every {{dd1}} of disparity error.
The negative sign means that a larger disparity gives a smaller depth.

The derivative is the limit of the ratio `change in Z / change in d` as the change in `d` goes to
zero. For a small error, `change in Z` is about `(dZ/dd) * change in d`, and the size of the error
is

`|change in Z| = f * B * |change in d| / d^2`

## Substitute depth for disparity

From `Z = f * B / d`, multiply by `d` to get `Z * d = f * B`, and divide by `Z` to get
`d = f * B / Z`. Squaring gives `d^2 = f^2 * B^2 / Z^2`. Put that into the error:

`|change in Z| = [f * B / (f^2 * B^2 / Z^2)] * |change in d| = Z^2 * |change in d| / (f * B)`

This is the stereo uncertainty equation. The error grows with the **square** of the distance.

For a disparity error of {{dd}} the error is {{dZ}} at {{Z}}, {{dZ2}} at {{Z2}}, {{dZ4}} at {{Z4}}
and {{dZ8}} at {{Z8}}. Doubling the distance multiplies the error by {{grow}}.

## When the approximation stops holding

The derivative is exact only for a vanishing error. With a whole-pixel error of {{dd1}} at
{{Z}}, the exact depth is {{Z_plus}} when the disparity is larger by that error and {{Z_minus}}
when it is smaller by that error. The tangent predicted {{slope}} each way, so the exact errors
are asymmetric, and at long range with a whole-pixel error the approximation is much less
accurate.

<!-- only: oak -->
## What the maker says, as an implication

The maker's page states a depth error below {{maker_pct}} for distances below {{Z_limit}}. Put in
the error law, an error of {{maker_pct}} of the distance at {{Z_limit}} needs a disparity error of
`maker_pct * f * B / Z_limit`, which is {{dd_maker}}. This is an implication, not a verdict: the
maker's figure holds only if the matching is finer than a fifth of a pixel, and the lesson does not
test the maker's claim.
<!-- end -->

## What subpixel does not guarantee

Subpixel matching reduces `change in d`, but it is not a guarantee of actual accuracy.
Calibration, texture, occlusion and wrong matches also matter, and none of them are in the
equation.

## Sources

{{sources}}
