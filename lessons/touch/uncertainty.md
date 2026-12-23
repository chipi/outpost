# Uncertainty: bounce, how often you look, and counting presses

## What LEGO does not say

A mechanical switch does not close once. When its two contacts meet they can touch and part several
times before they settle: this is called bounce, and it is a property of mechanical switches in
general. It is not something LEGO's pages describe. LEGO gives no bounce time for this sensor and
says nothing of debouncing, in the pages read.

<!-- only: ev3-touch -->
The kit's schematic for the EV3 sensor prints a switch, `SW1`, and two resistors, `R1` of 2.2K and
`R2` of 910R, and no other part, so if the readings are cleaned up it is in the brick's software,
and LEGO does not say whether it is.
<!-- end -->

So the numbers here are assumed, and each one's reason says so. Take a bounce, the time from the
signal's first change to its last, of {{t_bounce}}, in which the contacts close {{n_make}} times.
Each contact is a closing, and an opening lies between two closings, so the signal changes $2n - 1$
times in all. Between the first change and the last there are $2n - 2$ intervals, so the changes
are about {{gap}} apart if they are evenly spread. A program that counts every closing as a press
would count {{extra}} presses more than were made.

## How often you look

LEGO states no sample rate for either touch sensor, and a program's own loop decides how often it
looks at the sensor. Two assumed loops show the range: a fast one that looks every {{t_fast}} and a
slow one, busy with other blocks, that looks every {{t_slow}}.

The fast loop looks at the switch {{in_fast}} times while it bounces. It sees the chatter, and a
counter that reacts to each change counts the chatter. The slow loop lands inside the bounce with a
chance of only {{in_slow}}, so it mostly sees a clean press, but it has another problem.

:::figure figures/bounce-and-polling.svg
Top: the signal of the switch for one press, made and broken several times before it settles.
Bottom: a press drawn against the looks of a slow loop.

Draws: every number is assumed, because LEGO states none: the bounce {{t_bounce}} with
{{n_make}} closings, the gap {{gap}} between changes (a formula), a press of {{t_press}} and a slow
loop that looks every {{t_slow}}. The top panel is magnified and has a scale of its own; in the
bottom one the press and the time between looks are in the proportion of those two numbers. The
fast loop's looks are too close together to draw.
:::

## A press that falls between two looks

<!-- only: ev3-touch -->
LEGO's Help page describes this in its own example: the loop "tests the sensor only briefly after
the two Move blocks have completed. If you press and release the sensor while the Move blocks are
running, the Pressed state will not be seen."
<!-- end -->

A press lasts only as long as a finger is down. For an assumed press of {{t_press}}, the chance that
a loop that looks every {{t_slow}} looks during it is {{seen_slow}}; for the loop that looks every
{{t_fast}} it is {{seen_fast}}. The rest of the slow loop's presses are lost, and nothing in the
reading says that one was.

## Debouncing, and what it costs

The usual cure for bounce is to ignore a change for a short window after a first one. The window
must be at least as long as the bounce. An assumed window of {{window}} would hide all of the bounce
above. It has a price: a press and release shorter than two windows cannot be told apart, so the
fastest repeated pressing it can follow is {{max_cycles}}. This is the lesson's own arithmetic about
debouncing in general, and not a feature of LEGO's brick, which is not stated.

<!-- only: ev3-touch -->
## Bumped as a count of presses

LEGO built Bumped for this. Its Help page shows a table: after a press and a release the program
reads Bumped once, and reading it again says no, until the next press and release. A loop that
counts Bumped therefore counts each press once however long the finger stays down, and it does not
miss a tap that fell between two looks, so long as the sensor itself saw the tap. How often the
sensor itself looks, and whether it treats a bounce as one press, is not in any LEGO page read. The
Workshop cannot show that yet: it would need a recording of the sensor's raw switch.
<!-- end -->
<!-- only: nxt-touch -->
## Counting presses on the NXT

The product page says the sensor "can detect single or multiple button presses". How it counts, and
whether a bounce is one press or several, is not on the page read. A count of presses is only as
good as the rate at which the program looks and the way a bounce is handled, and the lesson has no
number from LEGO for either.
<!-- end -->

## Sources

{{sources}}
