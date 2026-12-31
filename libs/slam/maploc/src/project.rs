// From Pollen's microduck maploc at 094d4bb4, Apache-2.0, changed by us.
//! One view, placed in the plane: what it says about walls and free floor, in the mapper's odometry frame.
//!
//! The map is flat but a view's points have a height. A point below `floor_margin_m` is the floor: it proves free ground and
//! draws no wall. A point above `ceiling_m` is overhead and says nothing the robot's body cares about. A ray that met nothing
//! proves free ground up to where it ended.

use serde::{Deserialize, Serialize};

use crate::input::View;
use crate::se2::Pose2;

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(default, deny_unknown_fields)]
pub struct ProjectConfig {
    /// A point lower than this is floor. Method setting: the height a flat floor and its noise stay under.
    pub floor_margin_m: f64,
    /// A point higher than this is overhead, a table top or a shelf. Method setting: a low robot's body; a taller robot would
    /// say so in its start.
    pub ceiling_m: f64,
}

impl Default for ProjectConfig {
    fn default() -> Self {
        Self {
            floor_margin_m: 0.03,
            ceiling_m: 0.45,
        }
    }
}

/// What a view says, in the odometry frame's floor plane.
#[derive(Debug, Clone, Default, PartialEq)]
pub struct Projected {
    pub t_ns: u64,
    /// Obstacles: points inside the height band.
    pub hits: Vec<[f64; 2]>,
    /// Stretches of floor the rays proved clear. `ends_at_hit` marks a stretch that ends on an obstacle, so the cells right
    /// before the obstacle are not called free: a ray grazing a wall crosses cells the wall occupies.
    pub free: Vec<FreeRun>,
    /// Points that produced anything at all, for diagnostics.
    pub n_used: usize,
}

#[derive(Debug, Clone, Copy, PartialEq)]
pub struct FreeRun {
    pub from: [f64; 2],
    pub to: [f64; 2],
    pub ends_at_hit: bool,
}

pub struct Projector {
    cfg: ProjectConfig,
}

impl Projector {
    pub fn new(cfg: ProjectConfig) -> Self {
        Self { cfg }
    }

    pub fn config(&self) -> &ProjectConfig {
        &self.cfg
    }

    /// Place `v` with the planar pose of its own instant.
    pub fn project(&self, v: &View, pose: Pose2) -> Projected {
        let o = pose.apply([v.origin[0], v.origin[1]]);
        let mut out = Projected {
            t_ns: v.t_ns,
            ..Projected::default()
        };
        let ray = |p: [f64; 3], hit: bool, out: &mut Projected| {
            if p[2] > self.cfg.ceiling_m {
                return;
            }
            let q = pose.apply([p[0], p[1]]);
            let is_obstacle = hit && p[2] >= self.cfg.floor_margin_m;
            out.n_used += 1;
            if is_obstacle {
                out.hits.push(q);
            }
            if (q[0] - o[0]).hypot(q[1] - o[1]) > 1e-6 {
                out.free.push(FreeRun {
                    from: o,
                    to: q,
                    ends_at_hit: is_obstacle,
                });
            }
        };
        for &p in &v.points {
            ray(p, true, &mut out);
        }
        for &p in &v.free {
            ray(p, false, &mut out);
        }
        out
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    fn view(points: Vec<[f64; 3]>, free: Vec<[f64; 3]>) -> View {
        View {
            t_ns: 1,
            sensor: "test".into(),
            origin: [0.1, 0.0, 0.2],
            sigma_m: 0.01,
            points,
            free,
        }
    }

    #[test]
    fn a_hit_is_a_wall_and_clears_the_ground_before_it() {
        let p = Projector::new(ProjectConfig::default()).project(
            &view(vec![[1.0, 0.0, 0.2]], vec![]),
            Pose2::new(1.0, 2.0, std::f64::consts::FRAC_PI_2),
        );
        assert!((p.hits[0][0] - 1.0).abs() < 1e-9 && (p.hits[0][1] - 3.0).abs() < 1e-9, "{:?}", p.hits);
        assert!(p.free[0].ends_at_hit);
        assert!((p.free[0].from[1] - 2.1).abs() < 1e-9, "{:?}", p.free[0]);
    }

    #[test]
    fn the_floor_is_not_a_wall_and_a_table_top_is_not_either() {
        let p = Projector::new(ProjectConfig::default()).project(
            &view(vec![[1.0, 0.0, 0.0], [1.0, 0.1, 0.7]], vec![]),
            Pose2::IDENTITY,
        );
        assert!(p.hits.is_empty(), "{:?}", p.hits);
        assert_eq!(p.free.len(), 1);
        assert!(!p.free[0].ends_at_hit);
    }

    #[test]
    fn a_ray_that_met_nothing_clears_the_ground_and_draws_no_wall() {
        let p = Projector::new(ProjectConfig::default())
            .project(&view(vec![], vec![[4.0, 0.0, 0.2]]), Pose2::IDENTITY);
        assert!(p.hits.is_empty());
        assert!(!p.free[0].ends_at_hit);
    }
}
