# Integrating a rate into an angle

## Adding up the readings

A gyroscope gives a rate. To get an angle, add up the rate over time: each reading, times the time
since the last one, added to the angle so far.

$$
\mathrm{angle} \leftarrow \mathrm{angle} + \mathrm{rate}\cdot\mathrm{d}t
$$

<!-- only: imu, ev3-gyro -->
The sensor's own rate sets $\mathrm{d}t$. The maker gives {{gyro_rate}}, a reading every
{{period}} at the most. At the top of the sensor's range the angle can change by at most
{{step_max}} between two readings.
<!-- end -->

<!-- only: ev3-gyro -->
This is what the EV3's gyro does in its angle mode, and LEGO says so: the angle is the rate readings
added up over time (the sources at the end of the Beginner level).
<!-- end -->

## A constant bias becomes a growing angle

Suppose the gyroscope at rest does not read zero but a small constant {{bias}}, which is
{{bias_min}}. That is its bias. Every reading adds the same small error, and the sum of equal
errors grows in a straight line:

$$
\mathrm{error} = \mathrm{bias}\cdot t
$$

After {{t1}} the angle is wrong by {{err1}}. After {{t2}} it is wrong by {{err2}}, and after {{t3}}
by {{err3}}. Ten times the time is ten times the error, however good the sensor is in every other
way. The bias here is an assumed number, a round one to show the arithmetic, and not any maker's
figure: none of the makers read for this lesson publishes a gyroscope's zero rate offset.

:::figure figures/bias-drift.svg
Caption: A constant bias makes the angle's error a straight line in time: the error is the bias
times the time, so ten times the time is ten times the error. The flat line is the true angle.

Draws: the slope is the lesson's assumed bias {{bias}}; the times {{t1}}, {{t2}} and {{t3}} are the
lesson's assumed times and the errors {{err1}}, {{err2}} and {{err3}} are its formula
$\mathrm{bias}\cdot t$. Schematic, not to scale: the times are spaced evenly on the axis, not in
proportion.
:::

<!-- only: imu -->
## What the maker states for the BNO08X

CEVA does not give the raw gyroscope's bias. It does give a figure for the output of its game
rotation vector, an orientation the chip computes from the accelerometer and the gyroscope: a
heading drift of {{drift_fused}}, dynamic, with nominal calibration. At that rate the heading is
off by {{fused1}} after {{t1}}, by {{fused2}} after {{t2}} and by {{fused3}} after {{t3}}: still a
straight line, with a far shallower slope than the assumed bias above. The datasheet says the
figures in its table come from simulation (the sources at the end of the Beginner level).
<!-- end -->

<!-- only: ev3-gyro -->
## What LEGO states for the EV3

LEGO gives no drift rate. It gives an accuracy: plus or minus {{acc_deg}} within {{acc_span}}. As
a fraction of the angle turned that is {{acc_frac}}. If the assumed bias above were the whole
story, the {{acc_deg}} would be used up after {{t_budget}} of standing still. LEGO also says what
to do about it: resetting the angle to zero clears the error and defines a new starting point (the
sources at the end of the Beginner level).
<!-- end -->

<!-- only: iphone15pro -->
## The phone

Apple does not publish a bias or a drift for the phone, so the assumed bias above is the only
figure here, and it says what a gyroscope of that bias would do, not what the phone does. The
phone's own figure waits for a measurement.
<!-- end -->
