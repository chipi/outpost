# How wrong, and what the confidence means

## Two distances, two errors

The distance of a box from the depth image has the error of the depth image. The maker's claim is a
percentage of the distance, below {{maker_pct}} for objects nearer than {{Z4}}. At {{Z2}} that is at
most {{err2}}.

The distance from the box's size has a different error. If a box edge is {{dw}} off the object's
true edge, the width is off by the fraction $\mathrm{dw}/\mathrm{box}$, and the distance is off by
the same fraction of itself:

$$
\mathrm{error} = \frac{Z\,\mathrm{dw}}{\mathrm{box}} = \frac{Z^{2}\,\mathrm{dw}}{f\,S}
$$

which is {{dzb1}} at {{Z1}}, {{dzb2}} at {{Z2}} and {{dzb4}} at {{Z4}}. It grows with the square of
the distance, like the stereo error, and it holds only if the object's real width is known exactly.
The maker gives no accuracy for a box, so the {{dw}} is the lesson's own choice.

Set the two against each other: they are equal at

$$
\mathrm{distance} = \frac{\mathrm{percentage}\cdot f\,S}{\mathrm{dw}}
$$

which is {{cross}} with these numbers. Nearer than that, the box's size gives the smaller error, if
the size is known. Farther, up to {{Z4}}, the depth image does, by the maker's claim, which holds
only up to {{Z4}}: beyond it the maker states no depth error, and the lesson has nothing to set
against the box's error. A real object's width is never known exactly, so in practice the depth
reading is the one to use within the claim; the size is a way to check it.

## The confidence threshold

The camera drops every box whose confidence is not greater than a threshold the controller sets. The
dropped boxes never leave the camera, and nothing in the message that does arrive says what the
threshold was.

Raise the threshold and the camera sends fewer boxes. The ones lost are the least confident, which
are usually the likelier to be false, but some of them are real objects the model was unsure of:
more objects missed. Lower it and the camera sends more boxes: fewer objects missed, more false
boxes. Neither setting is right in itself. It depends on what a false box costs and what a missed
object costs, and that is a decision about the robot's task, not about the sensor.

A made-up example. A box the model is surer of has the confidence {{c_a}}, and a doubtful one
{{c_b}}. The distance above the threshold is the box's margin: a box is kept when its margin is
above zero.

- At the threshold {{t1}}, the margins are {{ma1}} and {{mb1}}: both kept.
- At {{t2}}, the value in Luxonis' own example, they are {{ma2}} and {{mb2}}: both kept, the
  doubtful one by a small margin.
- At {{t3}}, they are {{ma3}} and {{mb3}}: the doubtful box is dropped.

:::figure figures/box-and-confidence.svg
Caption: Two boxes in the camera's image, each with a class and a confidence. The camera keeps a
box whose confidence is above the threshold and drops the others; with this threshold, box B is
dropped.

Draws: the confidences {{c_a}} and {{c_b}} and the threshold {{t3}} are the lesson's made-up
example values, not measurements; the class names are placeholders. The positions on the
confidence bar follow those values, and the boxes' sizes and places in the image are schematic.
:::

A box whose confidence moves a little from frame to frame, near the threshold, appears and
disappears: the list flickers. A threshold set just under a confidence you care about leaves no room
for that.

The reader's viewer has a confidence floor of its own. It only hides boxes already received. It is
not the camera's threshold, which decides which boxes exist at all.

## What the confidence means, and what it does not

The maker's table describes it as "Score of the detection, from 0 to 1." The pages read for this
lesson do not say it is a probability, or that it is calibrated.

Suppose it were calibrated. Then of {{n}} boxes of confidence {{c_b}}, about {{right_if}} would be
real and {{wrong_if}} false. Whether that holds for this model, on this camera, in this room, is a
question only a test with the true answers known can settle. The lesson has no such test and gives
no accuracy figure for the model: the model page's numbers are for another input size.

The confidence is also not:

- **a measure of the box's position.** A box can be confidently the wrong size. Its edges set the
  size error above, and the confidence does not tell how exact they are.
- **a measure of the distance.** The distance comes from the depth image and has its own error.
- **comparable between models.** The same number from two networks does not mean the same thing.

## What this lesson ignores

The overlap threshold that removes duplicate boxes of one object, motion blur, lighting, an object
hidden behind another, and the confidence of each class separately. The numbers are nominal, and the
confidences are made up.

## Sources

{{sources}}
