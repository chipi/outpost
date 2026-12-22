# Beginner: a switch, pressed or released

## One switch, two states

A touch sensor is a button. LEGO's Hardware Developer Kit says: "The sensor consists of a basic
mechanical switch which can either be pressed or released." There is nothing between the two: the
sensor does not measure how far in the button is.

<!-- only: ev3-touch -->
LEGO's Help page says so: "It cannot measure how far or how hard the button is pressed in."

<!-- end -->

<!-- only: ev3-touch -->
## How the brick reads it

The kit says the sensor is "implemented as a pure analog sensor": the brick "continuously reads the
AD-value on pin 6" and decides from that value whether the switch is activated or not. The kit gives
no rate for this reading: "continuously" is all it says.

## Pressed, Released and Bumped

The EV3 software shows three states, and the Help page lists them in the order Released, Pressed,
Bumped. The first two are the switch as it is now. The third is a memory: LEGO says Bumped is true
if "the button has been pressed and released in the past", and the next Bumped "will then require a
new press and release". A program that asks only for Pressed can miss a quick tap that happened
between two of its questions; a program that asks for Bumped is told about it afterwards.

<!-- end -->
<!-- only: nxt-touch -->
## What LEGO says of the NXT's

LEGO's product page for the NXT touch sensor says it "reacts to touch and release" and "can detect
single or multiple button presses". The page read gives no more: no names for states, no rate, and
no part of how the brick reads it. The EV3 software's third state, a memory of a press that is past,
is not on this page, and the page read does not say the NXT's software has one.
<!-- end -->

## What this lesson ignores

How hard or how fast the button is pressed, the force the spring needs, the life of the switch and
the colour of the button are not in it, and no LEGO page read gives them. The numbers in the next
level are the lesson's own, marked as assumed, because LEGO gives none for a switch's bounce or for
the rate at which a program looks at it.

## Sources

{{sources}}
