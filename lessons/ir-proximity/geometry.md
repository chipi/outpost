# Geometry: where the sensor looks, and how the level falls with distance

## Two parts turned outward

LEGO's kit describes the sensor's angular sensitivity with a diagram "for the two individual IR
components place each with a 30 degree outwards turn angle", and says that "These two IR components
therefore overlap each other right in front of the IR sensor". The turn is {{angle}} for each. The
diagram is of sensitivity, not of a beam with an edge, so what follows is where each part's axis is,
not where the sensor stops seeing.

With each axis turned by that angle, it is a sideways distance
$\mathrm{distance}\cdot\tan(\mathrm{angle})$ from the middle line at a given distance: {{off1}} at
an assumed {{d_ref}}, {{off2}} at an assumed {{d_far}}. LEGO says the two overlap right in front of
the sensor; their axes themselves lie off to either side by that much. An object off to one side is
therefore not seen by the two parts in the same way as the same object in front.

:::figure figures/two-parts-turned-out.svg
A top view of the axes of the two parts, each turned outward, and how far each lies from the
middle line at two distances. Only the axes are drawn: LEGO's diagram is of sensitivity, so the
picture shows no edge of view.

Draws: the turn {{angle}} and the blind zone {{blind}} are facts of the sensor's page (LEGO's kit
and Help page); the distances {{d_ref}} and {{d_far}} are the lesson's assumed inputs; the offsets
{{off1}} and {{off2}} are its formulas. The turn, the two distances and the blind zone are drawn
on one scale; the size of the sensor is schematic.
:::

## How the level falls with distance

LEGO does not publish how the reflected level changes with distance. The lesson uses one common
model, and it is the lesson's own, not LEGO's: a large, flat, matt surface that fills the sensor's
view returns a level proportional to its reflectance and to one over the distance squared. A small
object returns less, and falls off faster. In the model, an object three times as far, {{d_far}}
against {{d_ref}}, returns only {{fall}} of the level.

The model gives no more than a feeling: LEGO's page says the Proximity value depends on "other
factors" too, and the lesson has no number for them.

## Close, and not close enough

LEGO's Help page says the sensor "cannot detect Proximity to an object that is very close to the
sensor", closer than about {{blind}}. Inside that distance there is no Proximity to read. The pages
read give no farthest distance, and no maximum range in a length is quoted here: LEGO's reading
scale ends at {{far}}, and it is a relative scale, so it carries no distance.

## Between two readings

A new measurement arrives every {{interval}}. An object that approaches at an assumed {{v}} moves
{{travel}} between two readings, so a program that waits for a threshold can be up to that much past
it when it sees it.

## Sources

{{sources}}
