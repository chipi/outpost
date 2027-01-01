// From Pollen's microduck maploc at 094d4bb4, Apache-2.0, changed by us.
//! A synthetic world with ground truth, for testing the mapper without a robot.
//!
//! Rooms are vertical prisms (walls, boxes, table legs and table tops) and the robot is a script of drives, stops and
//! carries. It produces the two streams the mapper consumes: movement at 50 Hz carrying odometry that drifts (distance scale,
//! gyro bias, sideways slip), and views of a fan of rays at a fixed height, at the sensor's rate. The truth is kept alongside,
//! so a test can ask how wrong the mapper is, not merely whether it ran. Deterministic, runs in milliseconds.

use crate::input::{Sample, View};
use crate::se2::{Pose2, wrap};

/// A convex polygon (counter-clockwise) extruded between two heights.
#[derive(Debug, Clone)]
pub struct Prism {
    pub poly: Vec<[f64; 2]>,
    pub z0: f64,
    pub z1: f64,
}

impl Prism {
    pub fn rect(x0: f64, y0: f64, x1: f64, y1: f64, z0: f64, z1: f64) -> Self {
        Self {
            poly: vec![[x0, y0], [x1, y0], [x1, y1], [x0, y1]],
            z0,
            z1,
        }
    }

    /// Distance along the unit ray `o + t·d` to where it enters, if it does, by clipping the ray
    /// against every face's half-space.
    fn hit(&self, o: [f64; 3], d: [f64; 3]) -> Option<f64> {
        let (mut t0, mut t1) = (f64::NEG_INFINITY, f64::INFINITY);
        let mut clip = |num: f64, den: f64| -> bool {
            // Inside where num + t·den <= 0.
            if den.abs() < 1e-12 {
                return num <= 0.0;
            }
            let t = -num / den;
            if den < 0.0 {
                t0 = t0.max(t);
            } else {
                t1 = t1.min(t);
            }
            true
        };
        let n = self.poly.len();
        for i in 0..n {
            let a = self.poly[i];
            let b = self.poly[(i + 1) % n];
            let nrm = [b[1] - a[1], a[0] - b[0]];
            if !clip(
                nrm[0] * (o[0] - a[0]) + nrm[1] * (o[1] - a[1]),
                nrm[0] * d[0] + nrm[1] * d[1],
            ) {
                return None;
            }
        }
        if !clip(self.z0 - o[2], -d[2]) || !clip(o[2] - self.z1, d[2]) {
            return None;
        }
        (t0 <= t1 && t0 > 0.0).then_some(t0)
    }
}

#[derive(Debug, Clone, Default)]
pub struct World {
    pub prisms: Vec<Prism>,
}

impl World {
    /// Nearest surface along a unit ray, the floor included.
    pub fn cast(&self, o: [f64; 3], d: [f64; 3]) -> Option<f64> {
        let mut best = (d[2] < -1e-9).then(|| -o[2] / d[2]);
        for p in &self.prisms {
            if let Some(t) = p.hit(o, d) {
                best = Some(best.map_or(t, |b: f64| b.min(t)));
            }
        }
        best
    }

    /// A walled room with one thin wall per side, `w × h`, its low corner at the origin.
    pub fn room(w: f64, h: f64) -> Self {
        let t = 0.05;
        Self {
            prisms: vec![
                Prism::rect(-t, -t, w + t, 0.0, 0.0, 1.0),
                Prism::rect(-t, h, w + t, h + t, 0.0, 1.0),
                Prism::rect(-t, 0.0, 0.0, h, 0.0, 1.0),
                Prism::rect(w, 0.0, w + t, h, 0.0, 1.0),
            ],
        }
    }

    pub fn with(mut self, p: Prism) -> Self {
        self.prisms.push(p);
        self
    }

    /// A table: four legs and a top at 0.7 m — open underneath for a low robot.
    pub fn with_table(self, x0: f64, y0: f64, x1: f64, y1: f64) -> Self {
        let l = 0.04;
        self.with(Prism::rect(x0, y0, x0 + l, y0 + l, 0.0, 0.7))
            .with(Prism::rect(x1 - l, y0, x1, y0 + l, 0.0, 0.7))
            .with(Prism::rect(x0, y1 - l, x0 + l, y1, 0.0, 0.7))
            .with(Prism::rect(x1 - l, y1 - l, x1, y1, 0.0, 0.7))
            .with(Prism::rect(x0, y0, x1, y1, 0.66, 0.7))
    }
}

/// How the robot's odometry lies.
#[derive(Debug, Clone, Copy)]
pub struct Drift {
    /// Distance scale error: odometry reads `1 + scale` times the distance driven.
    pub scale: f64,
    /// Sideways slip per metre driven, metres (a constant crab).
    pub slip_per_m: f64,
    /// Gyro bias left after fusion, rad/s.
    pub yaw_bias: f64,
    /// Gyro scale error on turns.
    pub yaw_scale: f64,
}

impl Drift {
    pub const NONE: Self = Self {
        scale: 0.0,
        slip_per_m: 0.0,
        yaw_bias: 0.0,
        yaw_scale: 0.0,
    };
}

/// A fan of horizontal rays at one height.
#[derive(Debug, Clone, Copy)]
pub struct Sensor {
    pub fov_rad: f64,
    pub rays: usize,
    pub near_m: f64,
    pub far_m: f64,
    /// How far ahead of the robot's origin the rays start.
    pub ahead_m: f64,
    pub up_m: f64,
    pub sigma_m: f64,
    pub hz: f64,
}

impl Sensor {
    /// A 69 degree depth camera's row of rays.
    pub const DEPTH: Self = Self {
        fov_rad: 69.0 * std::f64::consts::PI / 180.0,
        rays: 60,
        near_m: 0.4,
        far_m: 4.0,
        ahead_m: 0.08,
        up_m: 0.1,
        sigma_m: 0.015,
        hz: 5.0,
    };
}

#[derive(Debug, Clone, Copy)]
pub enum Step {
    /// Turn to face the target, then drive straight to it.
    Walk { to: [f64; 2] },
    /// Turn in place to a heading.
    Turn { yaw: f64 },
    /// Stand still for `secs`.
    Stop { secs: f64 },
    /// Carried to a pose with the wheels still: odometry's position freezes; the gyro keeps the heading.
    Carry { to: Pose2 },
}

pub struct Robot {
    pub world: World,
    pub drift: Drift,
    pub sensor: Sensor,
    pub truth: Pose2,
    pub odom: Pose2,
    pub t_ns: u64,
    next_view_ns: u64,
    rng: u64,
    /// The truth at each movement tick, for tests.
    pub truth_log: Vec<(u64, Pose2)>,
}

/// Something the robot emitted, in time order.
pub enum Out {
    Move(Sample),
    View(View),
}

const TICK_NS: u64 = 20_000_000;
const SPEED: f64 = 0.25;
const TURN_SPEED: f64 = 0.6;

impl Robot {
    /// The odometry frame begins at `start`, as a robot's does: the truth is where it stands in the world.
    pub fn new(world: World, start: Pose2, drift: Drift) -> Self {
        Self {
            world,
            drift,
            sensor: Sensor::DEPTH,
            truth: start,
            odom: Pose2::IDENTITY,
            t_ns: 1_000_000_000,
            next_view_ns: 1_000_000_000,
            rng: 0x2545_f491_4f6c_dd1d,
            truth_log: Vec::new(),
        }
    }

    fn noise(&mut self) -> f64 {
        // xorshift: deterministic, so a failing test fails the same way twice.
        self.rng ^= self.rng << 13;
        self.rng ^= self.rng >> 7;
        self.rng ^= self.rng << 17;
        (self.rng >> 11) as f64 / (1u64 << 53) as f64 - 0.5
    }

    /// Run a script, handing every emitted message to `sink` in time order.
    pub fn run(&mut self, steps: &[Step], sink: &mut dyn FnMut(Out)) {
        for &s in steps {
            match s {
                Step::Walk { to } => {
                    let yaw = (to[1] - self.truth.y).atan2(to[0] - self.truth.x);
                    self.turn_to(yaw, sink);
                    let dist = (to[0] - self.truth.x).hypot(to[1] - self.truth.y);
                    let n = (dist / (SPEED * TICK_NS as f64 * 1e-9)).ceil().max(1.0) as usize;
                    let step = dist / n as f64;
                    for _ in 0..n {
                        self.tick(Pose2::new(step, 0.0, 0.0), false, sink);
                    }
                }
                Step::Turn { yaw } => self.turn_to(yaw, sink),
                Step::Stop { secs } => {
                    for _ in 0..(secs / (TICK_NS as f64 * 1e-9)) as usize {
                        self.tick(Pose2::IDENTITY, false, sink);
                    }
                }
                Step::Carry { to } => {
                    for _ in 0..100 {
                        self.tick(Pose2::IDENTITY, true, sink);
                    }
                    let dyaw = wrap(to.yaw - self.truth.yaw);
                    self.truth = to;
                    // The gyro sees the turn; the wheels see nothing.
                    self.odom.yaw = wrap(self.odom.yaw + dyaw * (1.0 + self.drift.yaw_scale));
                    for _ in 0..50 {
                        self.tick(Pose2::IDENTITY, true, sink);
                    }
                }
            }
        }
    }

    fn turn_to(&mut self, yaw: f64, sink: &mut dyn FnMut(Out)) {
        let d = wrap(yaw - self.truth.yaw);
        let n = (d.abs() / (TURN_SPEED * TICK_NS as f64 * 1e-9)).ceil() as usize;
        for _ in 0..n {
            self.tick(Pose2::new(0.0, 0.0, d / n as f64), false, sink);
        }
    }

    /// Advance one control tick by `delta` in the body frame, emitting the movement and any view taken during it.
    fn tick(&mut self, delta: Pose2, carried: bool, sink: &mut dyn FnMut(Out)) {
        let dt = TICK_NS as f64 * 1e-9;
        self.truth = self.truth.compose(delta);
        if !carried {
            let d = self.drift;
            let lin = delta.x.hypot(delta.y);
            self.odom = self.odom.compose(Pose2::new(
                delta.x * (1.0 + d.scale),
                delta.y * (1.0 + d.scale) + d.slip_per_m * lin,
                delta.yaw * (1.0 + d.yaw_scale),
            ));
        }
        self.odom.yaw = wrap(self.odom.yaw + self.drift.yaw_bias * dt);
        self.t_ns += TICK_NS;
        self.truth_log.push((self.t_ns, self.truth));
        sink(Out::Move(Sample {
            t_ns: self.t_ns,
            x: self.odom.x,
            y: self.odom.y,
            yaw: self.odom.yaw,
        }));
        while self.next_view_ns <= self.t_ns {
            let t = self.next_view_ns;
            self.next_view_ns += (1e9 / self.sensor.hz) as u64;
            let v = self.view(t);
            sink(Out::View(v));
        }
    }

    fn view(&mut self, t_ns: u64) -> View {
        let s = self.sensor;
        let (sy, cy) = self.truth.yaw.sin_cos();
        let o = [
            self.truth.x + s.ahead_m * cy,
            self.truth.y + s.ahead_m * sy,
            s.up_m,
        ];
        let (mut points, mut free) = (Vec::new(), Vec::new());
        for i in 0..s.rays {
            let a = -s.fov_rad / 2.0 + s.fov_rad * (i as f64 + 0.5) / s.rays as f64;
            let d = [(self.truth.yaw + a).cos(), (self.truth.yaw + a).sin(), 0.0];
            let t = self.world.cast(o, d).unwrap_or(f64::INFINITY);
            if t < s.near_m {
                continue;
            }
            if t <= s.far_m {
                let r = t + s.sigma_m * 2.0 * self.noise();
                points.push([s.ahead_m + r * a.cos(), r * a.sin(), s.up_m]);
            } else {
                free.push([s.ahead_m + s.far_m * a.cos(), s.far_m * a.sin(), s.up_m]);
            }
        }
        View {
            t_ns,
            sensor: "sim".into(),
            origin: [s.ahead_m, 0.0, s.up_m],
            sigma_m: s.sigma_m,
            points,
            free,
        }
    }

    /// The true pose at a time.
    pub fn truth_at(&self, t_ns: u64) -> Option<Pose2> {
        let i = self.truth_log.partition_point(|(t, _)| *t <= t_ns);
        self.truth_log.get(i.checked_sub(1)?).map(|(_, p)| *p)
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn rays_hit_walls_tables_and_floor_where_they_should() {
        let w = World::room(4.0, 3.0).with_table(2.0, 1.0, 3.0, 2.0);
        // Level ray along +x from (1, 1.5, 0.25): passes under the table top (0.66 m) between the legs, reaches the far wall at
        // x = 4.
        let t = w.cast([1.0, 1.5, 0.25], [1.0, 0.0, 0.0]).unwrap();
        assert!((t - 3.0).abs() < 1e-9, "{t}");
        // Down at 45°: the floor at 0.25·√2.
        let s = std::f64::consts::FRAC_1_SQRT_2;
        let t = w.cast([1.0, 1.5, 0.25], [s, 0.0, -s]).unwrap();
        assert!((t - 0.25 * 2f64.sqrt()).abs() < 1e-9);
        // Through a leg at y = 1.02.
        let t = w.cast([1.0, 1.02, 0.25], [1.0, 0.0, 0.0]).unwrap();
        assert!((t - 1.0).abs() < 1e-9, "{t}");
    }
}
