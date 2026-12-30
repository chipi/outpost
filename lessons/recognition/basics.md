# Beginner: how a model puts a name to a thing

## It has seen many pictures, not many things

A recognition model has never held a mug. It was shown a very large number of pictures with words
beside them, and it was changed a little after each one, until its answer fitted the words. What is
left is a set of patterns: a handle beside a round body, a dark opening on top. When a new picture
fits the pattern well enough, it answers "mug" and says where in the picture.

So it does not look a thing up, and it does not reason about what a mug is for. It answers with
whatever the picture resembles most.

## Two ways to ask

**From a list.** A detector is trained for a fixed set of names and can answer with those only. It
is small and fast enough to run inside a camera. A thing outside its list gets the nearest name, or
no answer.

**In your own words.** Newer models learned pictures and sentences together, so you can ask for "a
red mug" though nobody ever put "red mug" on a list. They are larger, slower, and run on another
computer. In the words of the paper that made this way known, "natural language is used to reference
learned visual concepts".

## What makes it easy or hard

:::figure figures/near-and-far.svg
The same mug, three times, with fewer and fewer pixels. Nothing else has changed.

Draws: one simulator picture of a red mug, redrawn with squares {{cells_a}}, {{cells_b}} and
{{cells_c}} across the picture. The counts are the lesson's own choice, not a limit of any model.
:::

- **How large it is in the picture.** On the left the handle is plain. On the right it is gone, and
  so is the reason to say "mug" and not "can". The next level works out how many pixels a thing gets.
- **Which side it shows.** A book lying flat is a thin line. A cat from behind has no face.
- **What stands in front of it,** and how much of it is left.
- **Whether it looks like the pictures it learned from.** A model trained on photographs can do worse
  on drawn things, and the other way round.

## Three ways to be wrong

It can **miss** a thing that is there. It can give it the **wrong name**. And it can **see a thing
that is not there**, with the same calm words as when it is right. The last level is about telling
these apart.

## What this lesson ignores

How a network is built and the arithmetic inside it, and how fast it answers.

## Sources

{{sources}}
