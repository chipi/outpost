# Beginner: a detector's boxes, run on the camera

## What a detector gives

A detector looks at one image and answers with a list. Each entry has three parts: a **box**, the
rectangle in the image around something it recognised; a **class**, the name it gives that thing;
and a **confidence**, a number the maker calls the score of the detection, from 0 to 1. The list is
not a picture of the scene. It is a short report about it: a few rectangles, a few names and a few
numbers.

The detector can only answer with the classes it was trained on. The model this camera runs was
trained on a data set of everyday objects and names one of {{classes}} classes. Something outside
those classes gets the name of the nearest one, or no box at all; the detector has no way to say "I
do not know this".

## Run on the camera's own processor

The network does not run on the computer the camera is plugged into. It runs on the camera's own
chip, which Luxonis calls the RVC2 and rates at {{tops}} of processing power, {{tops_ai}} of it for
AI. A TOPS is a trillion operations each second; the maker's rating is a peak the chip is built for,
not the rate this model reaches. The share of the rating that the maker gives to AI is {{ai_share}}.

What crosses the cable is the list, not the work: a few boxes instead of a stream of pictures to be
searched on the host. The same chip also makes the depth image, so the camera does both at once.

## The model is named by its checksum

A name such as the model zoo's "yolov6-nano" is a label, and a label can come to point at other
bytes on another day. The reader names the model by its **sha256 checksum**, a fingerprint of the
model file's bytes: change one byte and the checksum changes. Every box the reader publishes comes
with the checksum of the model that made it, and a box without one is not published. The driver also
hashes the file it fetches and refuses to start when it differs from the checksum it was given.

So two sets of boxes with the same checksum came from the same network, and a different checksum
means different boxes are to be expected from the same scene. A model is also never "the newest": a
lab that compares runs needs to know which network each one used.

## How the box and the distance come together

The camera's detection node can take the depth image made by the same camera, lined up with the
colour image, and give each box a distance. How that distance is found, and how far to trust it, are
the next two levels. When the depth image has no reading inside a box, the reader leaves the
distance out; it never gives a zero.

## What this lesson ignores

How the network is built and trained, the speed of the chip on this model (the maker's model page
gives a rate for a variant with another input size, and none is used here), and the unit's real
intrinsics: the numbers are the maker's nominal ones.

## Sources

{{sources}}
