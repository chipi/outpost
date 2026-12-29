# The beam: a cone, not a line

## A cone from the sensor

The sensor does not look along a line. Sound leaves the transducer in a cone, and the reading is
the time of an echo from anywhere in the cone it hears: the nearest object that returns enough
sound, not the object straight ahead. The EV3 sensor's own help page says it has a wide field of
view and may detect a closer object off to the side instead of a farther one straight ahead (the
sources below).

<!-- only: ev3-us -->
## How wide the receiver is sensitive

The maker gives the receive transducer a beam angle of {{beam}}, approximately. That is a
sensitivity width, measured at a level the Hardware Developer Kit does not state, and not a sharp
edge: the receiver hears less and less off its axis. The Kit does not say whether the angle is the
full angle across or the angle to each side of the axis, and this lesson reads it as the full
angle across. It gives only the receive transducer's angle: how the sent sound is spread is not
published.

The cone the sensor reads over is narrower than that angle draws. What it hears from a target is
the product of the sent sound's pattern and the receiver's, and the sent sound's pattern is
unpublished, so the lesson cannot say how much narrower.

An angle $\mathrm{beam}$ spans $2\,d\tan\frac{\mathrm{beam}}{2}$ at the distance $d$. At {{d1}} that
is {{spot1}} across, and at the farthest distance the maker gives, {{range_max}}, it is {{spot_max}}
across: the width grows in proportion to the distance. These are upper bounds on how wide the
sensor's view is, at an unstated level. With an angle as wide as this one, an object well off to the
side can still be heard, as the EV3's help page says.

:::figure figures/beam-cone.svg
Caption: The receiver's sensitivity width has the full angle {{beam}}, at a level the maker does
not state; it is not a sharp edge, and the usable cone is narrower. Its width across grows in
proportion to the distance, from {{spot1}} at {{d1}} to {{spot_max}} at {{range_max}}.

Draws: the full angle {{beam}} is the maker's receive-beam angle, read as the full angle; the
widths {{spot1}} and {{spot_max}} are the lesson's formula $2\,d\tan\frac{\mathrm{beam}}{2}$ at
{{d1}} and {{range_max}}. The straight edges follow that proportion, but the angle and the two
distances are drawn schematically, not to scale, and a real edge is not straight.
:::

## How small a thing the sound can see

The Developer Kit gives no smallest target. Take a post {{post}} wide, a chair leg or a broom
handle. Seen from the sensor it covers an angle of $2\arctan\frac{\mathrm{width}}{2\,d}$:
{{post_angle}} at {{d1}}, and {{post_angle_far}} at {{range_max}}. At the near distance that is
{{post_share}} of the receiver's sensitivity angle. So a narrow post can fill very little of the
view and return very little of the sound, while a wall behind it fills the rest. The Developer Kit
says the sensor measures the nearest object, but an object that returns too little to be heard is
not the nearest as far as the sensor can tell. This lesson does not model how much sound comes
back, so it does not say at which distance a post of a given width is missed: only an experiment
can, and that is for the Workshop's later steps.
<!-- end -->

<!-- only: nxt-us -->
## The cone's width, which the page does not give

LEGO's pages for the NXT sensor, as read for this lesson, do not publish a beam angle, so this
lesson does not publish a width of the cone for it and does not borrow the EV3 sensor's. To find
it, put a wide flat target square to the sensor at a fixed distance, then move a narrow target
across the front of the sensor and mark where the reading falls back to the wall. Repeat at two
distances; the marks should lie on a cone, and the angle between them is the beam angle.

LEGO's page does say that objects that are very thin or small can be difficult for the sensor to
detect (the sources below).
<!-- end -->

## One distance, no direction

The reading is one number. It says how far the nearest echo came from and nothing about where in
the cone it came from: every point of an arc around the sensor gives the same reading. A program
that wants to mark the thing on a map has to choose a point of that arc, and the usual choice is
the axis, straight ahead.

An open door shows what that choice costs. Stand the sensor on the centre line of an opening
{{door}} wide, {{d1}} in front of it. Nothing is straight ahead. The nearest thing is the frame, on
both sides, and if it is inside the cone the reading is the distance to its edge:

$$
\mathrm{reading} = \sqrt{d^2 + \left(\frac{\mathrm{door}}{2}\right)^2}
$$

which is {{frame_read}}. The frame's edge is {{frame_side}} to the side of the axis. A program that
puts the echo on the axis marks a thing {{frame_read}} straight ahead: in the middle of the open
door, {{frame_past}} behind the line of the wall. The sensor was right and the mark is wrong.

:::figure figures/one-distance.svg
Caption: The nearest echo comes from the door's frame, {{frame_read}} away. Every point of the arc
gives that same reading, and the cross is where a program puts it that takes every echo for
something straight ahead: in the open door.

Draws: seen from above and to scale. The opening {{door}} and the distance {{d1}} are the lesson's
assumed inputs; {{frame_read}} is its formula. The cone is not drawn, because how wide it is in use
is not published.
:::

<!-- only: ev3-us -->
Whether this sensor hears the frame at {{frame_side}} is not known from the maker's pages: it is
inside half the receiver's angle, {{half}}, and the usable cone is narrower than that angle.
<!-- end -->

<!-- only: nxt-us -->
LEGO does not publish how wide this sensor's cone is, so whether it hears the frame at
{{frame_side}} is not known.
<!-- end -->

### What a program can do about it

- **Ask what is already known.** If the map has a wall inside the cone at about the measured
  distance, that wall can explain the echo, and there is no reason to mark a new thing.
- **Look from another place or another heading.** The frame moves to another distance; a thing that
  really stands in the opening stays where it was marked.

The first has a price. A new thing that stands beside a known wall, at the same distance, is
explained by the wall too, and so it is never marked. The wider the cone and the looser the rule,
the more is explained away. What a program should do near a thing it may have missed is a separate
question from what it draws on its map.

## A wall seen at an angle

A wide flat wall that is turned away from square to the sensor's axis does not give the distance
along the axis. The sound reaches the wall everywhere in the cone, and the nearest point of the
wall is the foot of the perpendicular from the sensor, which is turned from the axis by the same
angle as the wall. If that foot is inside the cone and the sound that gets there is strong
enough, the first echo comes from it and the reading is the perpendicular distance:

$$
\mathrm{reading} = d\cos(\mathrm{turn})
$$

for a wall whose point on the axis is $d$ away. With $d$ of {{d1}} and a turn of {{alpha}} the
reading is {{read_tilt}}, shorter by {{tilt_err}}. A wall at an angle is therefore read as
nearer than it is along the axis, and the more the wall is turned the more it is read short.

<!-- only: ev3-us -->
The foot of the perpendicular is inside the receiver's sensitivity width while the turn is less
than half the beam angle, {{half}} for this sensor, and the usable cone is narrower, so the turn
must be smaller still. Beyond it, the lesson's geometry has nothing to say about the reading.
<!-- end -->

<!-- only: nxt-us -->
How far the wall can be turned before the foot leaves the cone depends on the beam angle, which
LEGO does not publish for this sensor.
<!-- end -->

## Sources

{{sources}}
