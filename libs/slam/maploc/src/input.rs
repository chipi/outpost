// From Pollen's microduck maploc at 094d4bb4, Apache-2.0, changed by us.
//! What the mapper consumes, and the short history that lets a view meet the movement of its own instant.
//!
//! Movement and views come on one sender's clock, each with its `t_ns`. A view is placed with the pose interpolated to its own
//! instant, so a robot that turns while a sensor sweeps does not draw every wall twice; it waits until the movement brackets
//! its instant.

use std::collections::VecDeque;

use serde::{Deserialize, Serialize};

use crate::se2::{Pose2, wrap};

/// Where the wheels and the gyro say the robot is, in a frame that is never put right.
#[derive(Debug, Clone, Copy, PartialEq, Deserialize, Serialize)]
pub struct Sample {
    pub t_ns: u64,
    pub x: f64,
    pub y: f64,
    pub yaw: f64,
}

impl Sample {
    pub fn pose(&self) -> Pose2 {
        Pose2::new(self.x, self.y, self.yaw)
    }
}

/// One view of any distance sensor, in the robot's frame (x ahead, y left, z up from the floor).
#[derive(Debug, Clone, PartialEq, Deserialize, Serialize)]
pub struct View {
    pub t_ns: u64,
    #[serde(default)]
    pub sensor: String,
    /// Where the rays start.
    pub origin: [f64; 3],
    /// How far a measured distance may be off, metres.
    pub sigma_m: f64,
    /// Where a ray met a surface.
    pub points: Vec<[f64; 3]>,
    /// Where a ray that met nothing ended.
    #[serde(default)]
    pub free: Vec<[f64; 3]>,
}

/// The last couple of seconds of movement, for interpolating at a view's instant.
#[derive(Debug, Default)]
pub struct History {
    samples: VecDeque<Sample>,
}

/// Longer than any view can lag its movement, short enough to stay a few hundred samples.
const HISTORY_NS: u64 = 2_000_000_000;

/// Two samples further apart than this do not bracket anything: the stream stalled, and a pose
/// interpolated across the gap is invented.
const MAX_GAP_NS: u64 = 500_000_000;

impl History {
    pub fn push(&mut self, s: Sample) {
        if let Some(last) = self.samples.back()
            && s.t_ns <= last.t_ns
        {
            // Out of order or repeated: a sender that started over. Begin again rather than mix two clocks.
            if s.t_ns < last.t_ns {
                self.samples.clear();
            } else {
                return;
            }
        }
        self.samples.push_back(s);
        while let Some(front) = self.samples.front() {
            if s.t_ns - front.t_ns > HISTORY_NS {
                self.samples.pop_front();
            } else {
                break;
            }
        }
    }

    pub fn latest(&self) -> Option<&Sample> {
        self.samples.back()
    }

    /// Whether a view taken at `t_ns` can still be bracketed later, or never will be.
    pub fn covers(&self, t_ns: u64) -> Coverage {
        match (self.samples.front(), self.samples.back()) {
            (Some(f), Some(b)) if t_ns >= f.t_ns && t_ns <= b.t_ns => Coverage::Now,
            (Some(_), Some(b)) if t_ns > b.t_ns => Coverage::Later,
            _ => Coverage::Never,
        }
    }

    /// The pose at `t_ns`, interpolated between the two samples around it.
    pub fn at(&self, t_ns: u64) -> Option<Pose2> {
        let idx = self.samples.partition_point(|s| s.t_ns <= t_ns);
        if idx == 0 {
            return None;
        }
        let a = &self.samples[idx - 1];
        if a.t_ns == t_ns {
            return Some(a.pose());
        }
        let b = self.samples.get(idx)?;
        if b.t_ns - a.t_ns > MAX_GAP_NS {
            return None;
        }
        let u = (t_ns - a.t_ns) as f64 / (b.t_ns - a.t_ns) as f64;
        Some(Pose2::new(
            a.x + u * (b.x - a.x),
            a.y + u * (b.y - a.y),
            wrap(a.yaw + u * wrap(b.yaw - a.yaw)),
        ))
    }

    /// Planar speed over roughly the last `window_ns`: distance between the newest sample and the
    /// oldest one still inside the window, over the time between them.
    pub fn recent_speed(&self, window_ns: u64) -> Option<(f64, f64)> {
        let b = self.samples.back()?;
        let a = self
            .samples
            .iter()
            .find(|s| b.t_ns - s.t_ns <= window_ns)
            .filter(|a| a.t_ns < b.t_ns)?;
        let dt = (b.t_ns - a.t_ns) as f64 * 1e-9;
        let lin = (b.x - a.x).hypot(b.y - a.y) / dt;
        let ang = wrap(b.yaw - a.yaw).abs() / dt;
        Some((lin, ang))
    }
}

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum Coverage {
    Now,
    Later,
    Never,
}

#[cfg(test)]
mod tests {
    use super::*;

    fn sample(t_ns: u64, x: f64, yaw: f64) -> Sample {
        Sample { t_ns, x, y: 0.0, yaw }
    }

    #[test]
    fn interpolates_between_bracketing_samples() {
        let mut h = History::default();
        h.push(sample(1_000_000_000, 0.0, 3.1));
        h.push(sample(1_020_000_000, 0.02, -3.1));
        let p = h.at(1_010_000_000).unwrap();
        assert!((p.x - 0.01).abs() < 1e-12);
        // Across ±π the midpoint is π, not 0: interpolating the raw numbers would spin the robot round for one view.
        assert!(wrap(p.yaw - std::f64::consts::PI).abs() < 1e-9);
    }

    #[test]
    fn a_view_newer_than_the_history_waits_and_a_gap_is_not_bridged() {
        let mut h = History::default();
        h.push(sample(1_000_000_000, 0.0, 0.0));
        assert_eq!(h.covers(1_010_000_000), Coverage::Later);
        assert_eq!(h.covers(900_000_000), Coverage::Never);
        h.push(sample(2_000_000_000, 1.0, 0.0));
        // A second without movement: whatever the robot did in between, a straight line is not it.
        assert!(h.at(1_500_000_000).is_none());
    }
}
