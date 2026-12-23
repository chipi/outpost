# Integrating a rate into an angle

## Adding up the readings

A gyroscope gives a rate. To get an angle, add up the rate over time: each reading, times the time
since the last one, added to the angle so far.

$$
\mathrm{angle} \leftarrow \mathrm{angle} + \mathrm{rate}\cdot\mathrm{d}t
$$

<!-- only: imu, ev3-gyro -->
The sensor's rate sets $\mathrm{d}t$.
<!-- end -->

<!-- only: imu -->
The maker gives {{gyro_rate}} as the maximum rate at which the chip reports gyroscope data (its
table of maximum data rates), a report every {{period}} at the most. That is the rate of the
reports, not the rate at which the gyroscope itself samples: the maker does not give that in the
pages read. At the top of the range the angle can change by at most {{step_max}} between two
reports.
<!-- end -->

<!-- only: ev3-gyro -->
LEGO gives {{gyro_rate}} as the sensor's sample rate, a reading every {{period}}. At the top of the
sensor's range the angle can change by at most {{step_max}} between two readings.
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

:::chart bias-drift
A constant bias becomes an angle error that grows in a straight line with the time. The flat
reference is the true angle.

Draws: the line is the assumed bias {{bias}} times the time; the marks are at the times {{t1}},
{{t2}} and {{t3}}, the errors {{err1}}, {{err2}} and {{err3}}.
:::

<!-- only: imu -->
## What the maker states for the BNO08X

CEVA does not give the raw gyroscope's bias. It does give a figure for the output of its game
rotation vector, an orientation the chip computes from the accelerometer and the gyroscope: a
heading drift of {{drift_fused}}, dynamic, with nominal calibration. That rate belongs to a fused
estimator, not to the raw gyroscope, so it is not a gyroscope bias, and the assumed bias above is
not a figure of the same kind. If the heading kept drifting at that rate, a straight-line
extrapolation of it would be {{fused1}} after {{t1}}, {{fused2}} after {{t2}} and {{fused3}} after
{{t3}}: a linear extrapolation made here, not a figure the maker gives for those times. The
datasheet says the figures in its table come from simulation (the sources at the end of the
Beginner level).
<!-- end -->

<!-- only: ev3-gyro -->
## What LEGO states for the EV3

LEGO gives no drift rate. It gives an accuracy in one sentence: plus or minus {{acc_deg}} within
{{acc_span}}. The sentence can be read in two ways, and the lesson does not choose between them;
each is a hypothesis, not a finding. If the {{acc_deg}} is the most the angle is off for any turn
within {{acc_span}}, then, were the assumed bias above the whole story, it would be used up after
{{t_budget}} of standing still. If instead the error grows with the turn, it is {{acc_frac}} of the
angle turned. LEGO also says what to do about drift: resetting the angle to zero clears the error
and defines a new starting point (the sources at the end of the Beginner level).
<!-- end -->

<!-- only: iphone15pro -->
## The phone

Apple does not publish a bias or a drift for the phone, so the assumed bias above is the only
figure here, and it says what a gyroscope of that bias would do, not what the phone does. The
phone's own figure waits for a measurement.
<!-- end -->
