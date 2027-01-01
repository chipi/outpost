//! The heading a straight wall gives. One view of a metre of wall tells the robot's heading to a tenth of a degree; voted into
//! five-centimetre cells that is lost. So a keyframe keeps the directions of the straight walls its views saw, and the pose
//! graph ties the headings of keyframes that saw a wall run the same way. No right angles are assumed, only that a home's
//! walls run in few directions.
//!
//! Method settings, none a robot's.

use serde::{Deserialize, Serialize};
use std::f64::consts::PI;

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(default, deny_unknown_fields)]
pub struct WallConfig {
    /// A straight run shorter than this says nothing.
    pub least_m: f64,
    /// Every point of it lies this near its line.
    pub off_m: f64,
    /// Neighbouring points farther apart than this are not one surface.
    pub gap_m: f64,
    /// Views of one keyframe that must agree.
    pub min_views: u32,
    /// Two walls run the same way when they differ by less. A home may have real walls a few degrees apart, and tied they bend
    /// the map: at four degrees one with walls at 4, 5 and 6 came out turned by more than a degree. A robot whose heading is
    /// farther off than this is put right by what it recognises, not by a wall.
    pub same_rad: f64,
    /// Directions that differ by more than `same_rad` and less than this are too near to tell apart: where they are many, as
    /// along a curved wall, none is used.
    pub apart_rad: f64,
    /// How well a wall's direction is known. Measured on 5500 views: nine in ten within 0.7 degrees or better.
    pub sigma_rad: f64,
}

impl Default for WallConfig {
    fn default() -> Self {
        Self {
            least_m: 0.8,
            off_m: 0.03,
            gap_m: 0.3,
            min_views: 2,
            same_rad: 1f64.to_radians(),
            apart_rad: 12f64.to_radians(),
            sigma_rad: 0.3f64.to_radians(),
        }
    }
}

/// The difference of two line directions, nearest zero: a wall has no front.
pub fn half_turn(a: f64) -> f64 {
    a - (a / PI).round() * PI
}

/// The longest straight run of neighbouring points: its direction and its length.
pub fn straight(cfg: &WallConfig, p: &[[f64; 3]]) -> Option<(f64, f64)> {
    let dist = |a: [f64; 3], b: [f64; 3]| (a[0] - b[0]).hypot(a[1] - b[1]);
    let mut best: Option<(f64, f64)> = None;
    for run in p.chunk_by(|a, b| dist(*a, *b) <= cfg.gap_m) {
        for i in 0..run.len().saturating_sub(4) {
            for j in ((i + 4)..run.len()).rev() {
                let len = dist(run[i], run[j]);
                if len < best.map_or(cfg.least_m, |b| b.1) {
                    continue;
                }
                let (dir, off) = line(&run[i..=j]);
                if off < cfg.off_m {
                    best = Some((dir, len));
                    break;
                }
            }
        }
    }
    best
}

/// The direction of the line through `q`, and how far its farthest point is from it.
fn line(q: &[[f64; 3]]) -> (f64, f64) {
    let n = q.len() as f64;
    let (mx, my) = q.iter().fold((0.0, 0.0), |m, v| (m.0 + v[0] / n, m.1 + v[1] / n));
    let (mut xx, mut yy, mut xy) = (0.0, 0.0, 0.0);
    for v in q {
        let (x, y) = (v[0] - mx, v[1] - my);
        xx += x * x;
        yy += y * y;
        xy += x * y;
    }
    let dir = 0.5 * (2.0 * xy).atan2(xx - yy);
    let (s, c) = dir.sin_cos();
    let off = q.iter().map(|v| ((v[1] - my) * c - (v[0] - mx) * s).abs()).fold(0.0, f64::max);
    (dir, off)
}

/// The walls one keyframe saw, view by view.
#[derive(Debug, Clone, Default)]
pub struct Seen(Vec<(f64, f64, u32)>);

impl Seen {
    /// A wall at `dir`, `len` long: part of the mean of the views that saw it run that way.
    pub fn add(&mut self, cfg: &WallConfig, dir: f64, len: f64) {
        for w in &mut self.0 {
            let d = half_turn(dir - w.0);
            if d.abs() < 0.5 * cfg.same_rad {
                w.1 += len;
                w.0 += d * len / w.1;
                w.2 += 1;
                return;
            }
        }
        self.0.push((dir, len, 1));
    }

    pub fn walls(&self, cfg: &WallConfig) -> Vec<f64> {
        self.0.iter().filter(|w| w.2 >= cfg.min_views).map(|w| half_turn(w.0)).collect()
    }
}

/// Which earlier sightings a wall is tied to, `off` being each one's difference from it, oldest first: the first, the middle
/// and the last that run its way, so that a tie reaches back to the beginning. None when as much as a quarter of them runs
/// almost but not quite its way.
pub fn ties(cfg: &WallConfig, off: &[f64]) -> Vec<usize> {
    let same: Vec<usize> = (0..off.len()).filter(|&i| off[i].abs() < cfg.same_rad).collect();
    let near = off.iter().filter(|o| (cfg.same_rad..cfg.apart_rad).contains(&o.abs())).count();
    if same.is_empty() || 4 * near > same.len() {
        return Vec::new();
    }
    let mut to = vec![same[0], same[same.len() / 2], same[same.len() - 1]];
    to.dedup();
    to
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn two_walls_a_degree_and_a_half_apart_are_not_tied() {
        let (cfg, off) = (WallConfig::default(), 1.5f64.to_radians());
        assert!(ties(&cfg, &[off; 6]).is_empty());
        assert!(ties(&cfg, &[0.0, 0.0, off, off]).is_empty(), "where both were seen a wall's own direction is in doubt");
        assert_eq!(ties(&cfg, &[0.002, 0.001, 0.0]), vec![0, 1, 2]);
    }

    fn wall(from: [f64; 2], dir: f64, len: f64, n: usize) -> Vec<[f64; 3]> {
        (0..n)
            .map(|i| {
                let u = len * i as f64 / (n - 1) as f64;
                [from[0] + u * dir.cos(), from[1] + u * dir.sin(), 0.1]
            })
            .collect()
    }

    #[test]
    fn a_wall_gives_its_direction_whichever_way_it_is_read() {
        let cfg = WallConfig::default();
        for dir in [0.3, -1.2, 1.5] {
            let mut p = wall([1.0, 0.5], dir, 1.2, 20);
            assert!(half_turn(straight(&cfg, &p).unwrap().0 - dir).abs() < 1e-9);
            p.reverse();
            assert!(half_turn(straight(&cfg, &p).unwrap().0 - dir).abs() < 1e-9);
        }
    }

    #[test]
    fn a_short_wall_a_round_one_and_two_with_a_gap_give_none() {
        let cfg = WallConfig::default();
        assert!(straight(&cfg, &wall([1.0, 0.0], 0.0, 0.6, 20)).is_none());
        let round: Vec<_> = (0..30).map(|i| (0.05 * f64::from(i)).sin_cos()).map(|(s, c)| [0.8 * c, 0.8 * s, 0.1]).collect();
        assert!(straight(&cfg, &round).is_none());
        let mut two = wall([1.0, 0.0], 0.0, 0.5, 10);
        two.extend(wall([2.0, 0.0], 0.0, 0.5, 10));
        assert!(straight(&cfg, &two).is_none());
    }

    #[test]
    fn one_view_alone_is_not_believed() {
        let cfg = WallConfig::default();
        let mut s = Seen::default();
        s.add(&cfg, 0.1, 1.0);
        assert!(s.walls(&cfg).is_empty());
        s.add(&cfg, 0.1 + PI + 0.004, 1.0);
        assert!((s.walls(&cfg)[0] - 0.102).abs() < 1e-9);
    }

    #[test]
    fn a_tie_reaches_back_to_the_first_sighting() {
        let cfg = WallConfig::default();
        assert_eq!(ties(&cfg, &[0.005, 1.5, 0.01, 0.0, 1.57]), vec![0, 2, 3]);
        assert!(ties(&cfg, &[1.5, 1.57]).is_empty());
    }

    #[test]
    fn along_a_curved_wall_nothing_is_tied() {
        let cfg = WallConfig::default();
        let off: Vec<f64> = (0..20).map(|i| (1.5 * f64::from(i)).to_radians()).collect();
        assert!(ties(&cfg, &off).is_empty());
    }
}
