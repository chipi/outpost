# Beginner: what an accelerometer and a gyro measure

## Two sensors that are not what they sound like

An inertial sensor holds an accelerometer and a gyroscope, and some also a magnetometer. Neither of
the first two measures where the sensor is, or how it is turned.

An accelerometer measures the push on it, which physicists call specific force, and the push of the
ground against it counts. Lying still on a table it does not read zero: it reads gravity, {{g}},
pointing up. Only in free fall, when nothing pushes on it, does it read zero.

<!-- only: imu -->
CEVA's datasheet says it in a note (the sources at the end of this level): "the accelerometer will
measure gravity as acceleration".
<!-- end -->

A gyroscope measures angular rate: how fast the sensor is turning, not how far it has turned. A
sensor that turned a quarter turn and stopped reads zero again. At rest a gyroscope should read zero
on every axis, and what it reads instead is its zero rate offset, the thing the next level is about.

The two answer different questions. The accelerometer says which way is down, as long as nothing
else is pushing the sensor. The gyroscope says how fast the sensor is turning, as long as it is
within its range.

<!-- only: imu -->
## The BNO08X's range

The maker gives the accelerometer's range as plus or minus {{acc_range}}. Gravity takes {{g}} of
one side of that when the sensor is still: a resting accelerometer reads gravity as an upward
acceleration, opposite to gravity's pull. So {{headroom}} is left for acceleration opposite to
gravity (the direction it reads at rest), and {{headroom_other}} for acceleration along gravity,
before the reading is clipped. The range is the same either side; the headroom is not. The
gyroscope's range is {{gyro_range}}. A full
turn is {{turn}}, so the range is {{turns_max}}: that many full turns every second at the most. A
sensor spun faster than that is turning faster than the gyroscope can report.
<!-- end -->

<!-- only: ev3-gyro -->
## The EV3 gyro's range

LEGO says the gyro sensor supports rotation up to {{gyro_range}}, and that a rotation faster than
that gives unreliable angle readings (the sources at the end of this level). A full turn is
{{turn}}, so the range is {{turns_max}}: that many full turns every second at the most. The kit's
section on this sensor describes a rate and an angle, and does not describe an acceleration.
<!-- end -->

<!-- only: iphone15pro -->
## The phone's two sensors

Apple's page for the iPhone 15 Pro lists a "High dynamic range gyro" and a "High-g accelerometer"
among its sensors. It does not publish a range, a sample rate, a noise or a bias for either, and
"high" is not a number. The lesson therefore has no figure of Apple's to compute with, and uses the
assumed numbers it names, marked as assumed, wherever the phone is shown.
<!-- end -->

## What this lesson ignores

Temperature, scale errors, the sensor's axes not being square, vibration and what the sensor is
mounted on are not in these equations. The figures are the makers' nominal ones where a maker gave
one, and plainly assumed ones where none did.

## Sources

{{sources}}
