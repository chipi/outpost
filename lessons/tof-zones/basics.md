# Beginner: light's round trip

## Out and back, at the speed of light

A time-of-flight sensor sends a short pulse of light, waits for it to come back from a target and
turns the waiting time into a distance. The light goes to the target and returns, so the path it
covers is the distance times {{k}}, and the distance is half of what the light travelled:
$\mathrm{distance} = \frac{c\,t}{2}$. Turned around, the time of one round trip over a given
distance is

$$
t = \frac{2\,\mathrm{distance}}{c}
$$

where $c$ is the speed of light. Here it is {{c}}, its value in vacuum; in air it is a little lower,
and the lesson does not correct for that. Light is fast, so the times are short: a nanosecond is a
billionth of a second, a picosecond a thousandth of that.

<!-- only: tof -->
## The farthest and the nearest echo

On this sensor's page the maker gives the farthest distance a zone reads as {{range_max}} and the
nearest as {{range_min}}. A round trip over the farthest distance takes {{t_max}}. Over the nearest
it takes {{t_min}}. The sensor has to tell a target at the nearest distance from the sensor's own
light, and a target at one distance from another, by differences in the arrival time that are far
shorter than the trip itself.

How short, the maker's accuracy shows: for the 8x8 mode, a white target in the nearest band of
distances, the datasheet gives {{acc_near}}. Light covers that out and back in {{t_acc}}, a few tens
of picoseconds. The Workshop shows this beside the fact on the sensor's page as what the figure
implies, and does not judge the maker's figure.

## How the sensor times the light

The maker says the receiver is an array of single photon avalanche diodes, SPADs, and that the
sensor uses histograms and compensates for a cover glass in front of it (the quotes are in the
sources below). A SPAD answers to a single photon, and a histogram, in general, is a count of events
sorted into bins; here the bins would be arrival times. The datasheet pages read for this lesson do
not describe the algorithm, and do not use the words direct or indirect time of flight, so the
lesson does not say which this is.
<!-- end -->

<!-- only: iphone15pro -->
## The phone's LiDAR Scanner

Apple's page for the iPhone 15 Pro lists a LiDAR Scanner and says it enables Night mode portraits.
It does not publish how far it reads, how many points it measures or how wide its view is. The only
distance Apple states for a LiDAR Scanner is {{range_phone}}, in a press release for another
device, the 2020 iPad Pro; here it is an assumed number, only to set the scale. A round trip over
that distance takes {{t_phone}}. That is in nanoseconds, the scale of the "nano-second speeds"
Apple's press release for that device speaks of. Apple's words for the scanner on the iPhone 12
Pro, "measure light distance" (the sources below), do not use the words time of flight. That the
scanner times light is an inference from them, and from the "nano-second speeds" above, not
something Apple's pages say; on that inference it is not a pair of cameras, and the stereo lesson's
error that grows with the square of the distance would not apply to it.
<!-- end -->

## What this lesson ignores

The shape of the light pulse, the electronics that time it, the speed of light in air, and what the
sensor does to the histogram before it reports a distance are not in these equations. The numbers
are the makers' nominal ones, not a measurement of any unit.

## Sources

{{sources}}
