// From Pollen's microduck maploc at 094d4bb4, Apache-2.0, changed by us.
//! The whole loop: movement and views in, keyframes, a pose graph and a pose in the map out.
//!
//! A program drives it from its input; the tests drive it from a synthetic world. Nothing here does IO, so both run the same
//! decisions, and all time comes from the messages.
//!
//! # The cycle
//!
//! The robot drives; its wheels and gyro carry the pose. A **keyframe** collects the views of a short stretch: it closes
//! after `drive_keyframe_m` of path or `drive_keyframe_rad` of turn, or, with the stop policy, when the robot has stood
//! still for a moment and moves again. A closed keyframe is placed:
//!
//! 1. **Predicted** where odometry says, relative to the last keyframe.
//! 2. **Matched** against the map around that prediction, inside a window as wide as odometry's uncertainty since the last
//!    match. The match becomes an edge with its own covariance, only in the directions the scan actually pins (see
//!    [`crate::matcher`]).
//! 3. **Loop-checked** against parts of the map the robot left long ago, with a wide search. Accepted only when two
//!    consecutive keyframes agree on the same correction.
//! 4. **Optimized**, and the map-from-odometry transform updated from the keyframe's new pose. Only the keyframe's
//!    neighbourhood is re-solved: its last few keyframes, everything older held still. The whole graph is re-solved when an
//!    edge spans it (a loop closure, a relocalization) and every so many keyframes.
//!
//! A keyframe at a place the map already has twice is **covered**: its scan is not kept. Matched, its pose stays in the graph
//! as a node without a scan; unmatched, it is dropped and odometry carries on past it.
//!
//! # Losing and finding itself
//!
//! Two things break odometry's chain: a start from a saved home (a fresh odometry frame whose relation to the home is
//! unknown), and two keyframes in a row that put a wall where the map has seen clear floor. After each the mapper is
//! **lost**. Keyframes made while lost go into an **island**: a piece of graph chained by odometry but not attached to the
//! map. Each new one is searched for in the map, with the last few of the island as one wider scan, and when two consecutive
//! keyframes agree the island is joined to the map and tracking resumes. A robot that lost itself by contradiction is
//! searched for only as far from where it was last sure as its wheels can have taken it; a robot that began from a saved
//! home is searched for in the whole map.

use serde::{Deserialize, Serialize};
use std::collections::VecDeque;

use crate::field::{Field, FieldConfig};
use crate::graph::{Edge, EdgeKind, Graph, GraphConfig, Mat3, OdometryNoise, info_in_frame};
use crate::grid::OccupancyGrid;
use crate::input::{Coverage, History, Sample, View};
use crate::keyframe::{Keyframe, KeyframeBuilder, KeyframeConfig};
use crate::matcher::{MatchConfig, MatchResult, Window, match_local, match_wide};
use crate::project::{ProjectConfig, Projector};
use crate::se2::{Pose2, wrap};
use crate::walls::{Seen, WallConfig, half_turn, straight, ties};

/// When a keyframe closes and the next opens.
#[derive(Debug, Clone, Copy, PartialEq, Eq, Serialize, Deserialize)]
#[serde(rename_all = "snake_case")]
pub enum KeyframePolicy {
    /// After some path or turn, whatever the robot is doing: places are kept while driving.
    Driving,
    /// Only while the robot stands still. A robot that stops and looks round gets its places; one that never stops gets none.
    Stops,
}

/// The method's own settings, in one place. A robot's values (how far its wheels may be off, how noisy its sensor is) do not
/// live here: they come with the start and the views.
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(default, deny_unknown_fields)]
pub struct MapperConfig {
    pub walls: WallConfig,
    pub project: ProjectConfig,
    pub keyframe: KeyframeConfig,
    pub field: FieldConfig,
    pub matcher: MatchConfig,
    pub graph: GraphConfig,
    /// Set from the start message; the numbers here are for tests that have no start.
    pub odometry: OdometryNoise,
    pub policy: KeyframePolicy,
    /// Driving policy: a keyframe closes after this much path, or this much turn. Close enough that neighbours overlap and
    /// odometry inside one is rigid to a centimetre or two; far enough apart that a few views vote in each.
    pub drive_keyframe_m: f64,
    pub drive_keyframe_rad: f64,
    /// Stop policy: stillness required before a stop opens a keyframe.
    pub settle_s: f64,
    /// Odometry speeds below which the robot counts as standing.
    pub still_speed_mps: f64,
    pub still_turn_rps: f64,
    /// Keyframes within this of a prediction make up the map it is matched against.
    pub local_radius_m: f64,
    pub local_max_keyframes: usize,
    /// Tracking match window, bounds.
    pub track_min_xy_m: f64,
    pub track_max_xy_m: f64,
    pub track_min_yaw_rad: f64,
    pub track_max_yaw_rad: f64,
    /// A tracking match is believed when at least this share of its obstacles land within one σ of a mapped wall and at
    /// most `max_conflict` on seen-clear floor.
    pub min_hit_frac: f64,
    pub min_known_frac: f64,
    pub max_conflict: f64,
    pub min_match_points: usize,
    /// A keyframe contradicts the map when this much of where its obstacles land is known to the map, and more than twice
    /// `max_conflict` of them land on floor the map saw clear. Only such points speak against the map: a wall where the map
    /// knows nothing is new, and a wall that merely misses mapped ones is a poor match, not a contradiction.
    pub contradiction_known_frac: f64,
    /// A loop candidate must be at least this far back along the path driven.
    pub loop_min_path_m: f64,
    /// Loop search radius: grows with the path driven since the last correction.
    pub loop_base_m: f64,
    pub loop_per_m: f64,
    pub loop_max_m: f64,
    pub loop_half_yaw_rad: f64,
    /// Wide-search acceptance: the best pose must be this much more likely (log, tempered) than the best elsewhere, pin all
    /// three directions, and the scan must span this much of the circle.
    pub wide_min_margin: f64,
    pub wide_min_hit_frac: f64,
    pub wide_min_span_rad: f64,
    /// Two consecutive wide matches agree when their implied corrections differ by less than this.
    pub agree_m: f64,
    pub agree_rad: f64,
    /// From a saved home: how far the robot may have been moved while off before the search widens to the whole map.
    pub boot_xy_tol_m: f64,
    pub boot_yaw_tol_rad: f64,
    /// Keyframes chained into one scan for a wide search.
    pub composite_keyframes: usize,
    /// A wide match's position is pinned when its spread is under this, in its least-constrained direction. Absolute, not a
    /// fraction of the window: a whole-map window makes "40 % of the window" a metre.
    pub reloc_max_sigma_xy_m: f64,
    /// Its heading is pinned when the scan narrows it this far, or when the window was already this narrow.
    pub reloc_max_sigma_yaw_rad: f64,
    pub reloc_yaw_prior_rad: f64,
    /// A robot that lost itself by contradiction is searched for within this many odometry spreads of where it was last
    /// sure, and never nearer than `lost_reach_min_m`.
    pub lost_reach_sigmas: f64,
    pub lost_reach_min_m: f64,
    /// A tracking match moving a keyframe further than this from where odometry put it is not believed: odometry between two
    /// keyframes is good to a few centimetres, and a narrow scan that fits 40 cm away is fitting the wrong wall.
    pub track_max_correction_m: f64,
    /// Relocalization candidates an island keeps for a later keyframe to agree with.
    pub reloc_candidates: usize,
    pub track_max_correction_rad: f64,
    /// A keyframe re-solves this many of the newest keyframes, itself included; older ones are held.
    pub local_optimize_keyframes: usize,
    /// ...and the whole graph is re-solved every this many keyframes, whatever happened.
    pub full_optimize_every: usize,
    /// A keyframe is covered when keyframes of the map stood within this of where it is, facing within this, and saw about
    /// as much, and, for its pose to be kept, the match is this clean.
    pub cover_xy_m: f64,
    pub cover_yaw_rad: f64,
    pub cover_min_hit_frac: f64,
    pub cover_max_conflict: f64,
    /// ...and this many keyframes already cover it: the map keeps a second view of every place.
    pub cover_min_keyframes: usize,
    /// A map with fewer keyframes than this is not searched for when the robot is lost: there is too little of it to
    /// recognise. It starts over.
    pub min_map_keyframes: usize,
    /// An island this large, and at least twice the size of the map it cannot join, becomes the map.
    pub island_takeover_keyframes: usize,
    /// The place is `unsure` when its spread, as a distance, is above this.
    pub unsure_sigma_m: f64,
    pub unsure_sigma_rad: f64,
}

impl Default for MapperConfig {
    fn default() -> Self {
        Self {
            walls: WallConfig::default(),
            project: ProjectConfig::default(),
            keyframe: KeyframeConfig::default(),
            field: FieldConfig::default(),
            matcher: MatchConfig::default(),
            graph: GraphConfig::default(),
            odometry: OdometryNoise::default(),
            policy: KeyframePolicy::Driving,
            drive_keyframe_m: 0.3,
            drive_keyframe_rad: 0.35,
            settle_s: 0.4,
            still_speed_mps: 0.03,
            still_turn_rps: 0.08,
            local_radius_m: 2.5,
            local_max_keyframes: 12,
            track_min_xy_m: 0.15,
            track_max_xy_m: 0.40,
            track_min_yaw_rad: 6f64.to_radians(),
            track_max_yaw_rad: 12f64.to_radians(),
            min_hit_frac: 0.5,
            min_known_frac: 0.3,
            max_conflict: 0.15,
            min_match_points: 15,
            contradiction_known_frac: 0.5,
            loop_min_path_m: 3.0,
            loop_base_m: 0.3,
            loop_per_m: 0.1,
            loop_max_m: 2.0,
            loop_half_yaw_rad: 8f64.to_radians(),
            wide_min_margin: 3.0,
            wide_min_hit_frac: 0.6,
            wide_min_span_rad: 60f64.to_radians(),
            // Two candidates are a few seconds of odometry apart, good to a few cm each.
            agree_m: 0.25,
            agree_rad: 4f64.to_radians(),
            boot_xy_tol_m: 0.3,
            boot_yaw_tol_rad: 15f64.to_radians(),
            composite_keyframes: 3,
            reloc_max_sigma_xy_m: 0.08,
            reloc_max_sigma_yaw_rad: 3f64.to_radians(),
            reloc_yaw_prior_rad: 10f64.to_radians(),
            lost_reach_sigmas: 3.0,
            lost_reach_min_m: 0.3,
            track_max_correction_m: 0.10,
            reloc_candidates: 3,
            track_max_correction_rad: 3f64.to_radians(),
            local_optimize_keyframes: 10,
            full_optimize_every: 50,
            cover_xy_m: 0.25,
            cover_yaw_rad: 20f64.to_radians(),
            // Stricter than a believed match: a keyframe that sees something the map does not explain is kept.
            cover_min_hit_frac: 0.7,
            cover_max_conflict: 0.05,
            cover_min_keyframes: 2,
            min_map_keyframes: 3,
            island_takeover_keyframes: 12,
            unsure_sigma_m: 0.25,
            unsure_sigma_rad: 5f64.to_radians(),
        }
    }
}

/// Why the mapper does not know where it is.
#[derive(Debug, Clone, Copy, PartialEq, Eq, Serialize, Deserialize)]
#[serde(rename_all = "snake_case")]
pub enum LostCause {
    /// It began from a saved home.
    Boot,
    /// Keyframes stopped agreeing with the map.
    Contradiction,
}

/// What is still known while lost.
#[derive(Debug, Clone, Copy, PartialEq)]
enum Hint {
    /// Nothing: search the whole map at every heading.
    None,
    /// A pose in the map where the robot probably is, given in the odometry frame of the moment via `map_from_odom` (so a
    /// robot that drove a little while lost is still predicted).
    Pose {
        map_from_odom: Pose2,
        xy_tol: f64,
        yaw_tol: f64,
    },
    /// After a start from a saved home: the map pose it was switched off at. The new odometry frame's relation to the map is
    /// unknown, so this applies to the first keyframe of the island only.
    Parked {
        pose: Pose2,
        xy_tol: f64,
        yaw_tol: f64,
    },
}

#[derive(Debug, Clone, Copy, PartialEq)]
enum Loc {
    Tracking { map_from_odom: Pose2 },
    Lost { cause: LostCause, hint: Hint },
}

/// What happened, for logs and the bench.
#[derive(Debug, Clone, PartialEq)]
pub enum Event {
    Keyframe {
        id: u32,
        frames: u32,
        occ: usize,
        free: usize,
        /// The tracking match, when there was a map to match against.
        matched: Option<MatchSummary>,
    },
    /// A stop that was too short to keep.
    Discarded {
        frames: u32,
    },
    /// A stop at a place the map already covers: its scan is not kept. `by` is the nearest keyframe
    /// that covers it. With a believed match the stop is still a node of the graph, without a scan;
    /// without one it is dropped.
    Covered {
        by: usize,
        frames: u32,
        matched: Option<MatchSummary>,
    },
    LoopClosed {
        from: usize,
        to: usize,
        correction: Pose2,
    },
    Lost {
        cause: LostCause,
    },
    /// The whole net was put right; `most_m` is how far the node that moved most moved.
    PutRight {
        most_m: f64,
        map: u32,
    },
    Relocalized {
        node: usize,
        pose: Pose2,
        after_keyframes: usize,
    },
    /// The map was replaced: too young to be searched for when the robot went lost, or outgrown
    /// by the island the robot built since. `kept` keyframes of the island start the new map.
    MapRestarted {
        dropped: usize,
        kept: usize,
    },
    /// An edge the optimized graph refused, removed.
    EdgeRejected {
        kind: EdgeKind,
        from: usize,
        to: usize,
    },
    /// A relocalization search, and how it went: where it looked, what it found, and which gate
    /// refused it if one did. Logged every time — a robot that stays lost must say why.
    Searched {
        node: usize,
        /// `nearby`, `parked` or `anywhere`.
        scope: &'static str,
        half_xy: f64,
        half_yaw: f64,
        found: Option<Pose2>,
        outcome: String,
    },
}

/// How a tracking match went, believed or not.
#[derive(Debug, Clone, PartialEq)]
pub struct MatchSummary {
    pub accepted: bool,
    pub rank: usize,
    /// The matched pose relative to odometry's prediction.
    pub correction: Pose2,
    pub hit_frac: f64,
    pub known_frac: f64,
    pub conflict_frac: f64,
    pub n_points: usize,
    /// Spread of the match, per direction: metres, metres, degrees.
    pub sigma: [f64; 3],
}

/// A wide match waiting for the next stop to agree with it.
#[derive(Debug, Clone)]
struct Pending {
    node: usize,
    m: MatchResult,
    /// The map-from-odometry transform the match implies.
    implied: Pose2,
    ref_node: usize,
}

/// What the mapper saves: everything needed to resume after a reboot.
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
pub struct Session {
    pub version: u32,
    pub keyframes: Vec<Keyframe>,
    pub graph: Graph,
    pub island: Vec<u32>,
    /// The map pose at the last moment it was known, for the boot hint.
    pub last_pose: Option<Pose2>,
}

pub const SESSION_VERSION: u32 = 1;

/// A full re-solve that moves no node further than this changed nothing a map's user would see.
const PUT_RIGHT_MIN_M: f64 = 0.01;

/// A keyframe contradicts the map: it is known to the map, and its obstacles land on floor the map saw clear.
fn contradicts(cfg: &MapperConfig, m: &MatchResult) -> bool {
    m.n_points >= cfg.min_match_points
        && m.known_frac >= cfg.contradiction_known_frac
        && m.conflict_frac > 2.0 * cfg.max_conflict
}

pub struct Mapper {
    /// Walls the open keyframe's views saw, in the odometry frame.
    seen: Seen,
    cfg: MapperConfig,
    projector: Projector,
    history: History,
    pending_views: VecDeque<View>,
    /// The widest view noise seen, which the matcher's wall spread is built from.
    view_sigma: f64,
    /// The last known map-from-odometry transform, kept while lost so that a place can still be guessed.
    guess: Pose2,
    map_version: u32,
    builder: Option<KeyframeBuilder>,
    builder_path: f64,
    builder_turn: f64,
    still_since: Option<u64>,

    keyframes: Vec<Keyframe>,
    graph: Graph,
    /// Per node: which piece of graph it belongs to. The map is the island of node 0.
    island: Vec<u32>,
    next_island: u32,
    /// Cumulative odometry path and turn at each node — loop candidates must be far back along
    /// the walk, and odometry edges are weighted by what was walked.
    path_at: Vec<f64>,
    turn_at: Vec<f64>,

    loc: Loc,
    /// The node the next keyframe chains to by odometry, if the chain is unbroken.
    chain: Option<usize>,
    /// Stops placed since the whole graph was last re-solved.
    since_full: usize,
    path: f64,
    turn: f64,
    last_odom: Option<Sample>,
    /// Path walked since a match last pinned the pose, for the tracking window.
    path_since_match: f64,
    /// Turn and time since a match last pinned the heading, for the tracking window's yaw.
    turn_since_yaw: f64,
    t_yaw_ns: u64,
    /// Path walked since a loop closure or relocalization, for the loop window.
    path_since_anchor: f64,
    contradictions: u32,
    /// A stop that contradicted the map, held out until the next one decides.
    suspect: Option<Keyframe>,
    pending_loop: Option<Pending>,
    /// The island's latest relocalization candidates, newest last — a few, so one wrong
    /// candidate between two right ones does not stop them agreeing.
    pending_reloc: Vec<Pending>,
    lost_keyframes: usize,
    last_pose: Option<Pose2>,
    events: Vec<Event>,
}

impl Mapper {
    pub fn new(cfg: MapperConfig) -> Self {
        Self {
            seen: Seen::default(),
            projector: Projector::new(cfg.project.clone()),
            cfg,
            history: History::default(),
            pending_views: VecDeque::new(),
            view_sigma: 0.0,
            guess: Pose2::IDENTITY,
            map_version: 0,
            builder: None,
            builder_path: 0.0,
            builder_turn: 0.0,
            still_since: None,
            keyframes: Vec::new(),
            graph: Graph::default(),
            island: Vec::new(),
            next_island: 1,
            path_at: Vec::new(),
            turn_at: Vec::new(),
            loc: Loc::Tracking {
                map_from_odom: Pose2::IDENTITY,
            },
            chain: None,
            since_full: 0,
            path: 0.0,
            turn: 0.0,
            last_odom: None,
            path_since_match: 0.0,
            turn_since_yaw: 0.0,
            t_yaw_ns: 0,
            path_since_anchor: 0.0,
            contradictions: 0,
            suspect: None,
            pending_loop: None,
            pending_reloc: Vec::new(),
            lost_keyframes: 0,
            last_pose: None,
            events: Vec::new(),
        }
    }

    /// Resume a saved map. The robot was off, so it does not know where it is until a stop or
    /// two confirm it — first where it was switched off, then anywhere.
    pub fn resume(cfg: MapperConfig, s: Session) -> Self {
        let mut m = Self::new(cfg);
        m.next_island = s.island.iter().copied().max().unwrap_or(0) + 1;
        m.keyframes = s.keyframes;
        m.graph = s.graph;
        m.island = s.island;
        // Saved nodes are as far back along the walk as anything can be: every one of them is a
        // loop candidate for this session's stops.
        m.path_at = vec![f64::NEG_INFINITY; m.keyframes.len()];
        m.turn_at = vec![0.0; m.keyframes.len()];
        m.last_pose = s.last_pose;
        if !m.keyframes.is_empty() {
            let hint = match s.last_pose {
                Some(pose) => Hint::Parked {
                    pose,
                    xy_tol: m.cfg.boot_xy_tol_m,
                    yaw_tol: m.cfg.boot_yaw_tol_rad,
                },
                None => Hint::None,
            };
            m.loc = Loc::Lost {
                cause: LostCause::Boot,
                hint,
            };
        }
        m
    }

    pub fn session(&self) -> Session {
        Session {
            version: SESSION_VERSION,
            keyframes: self.keyframes.clone(),
            graph: self.graph.clone(),
            island: self.island.clone(),
            last_pose: self.pose().or(self.last_pose),
        }
    }

    pub fn take_events(&mut self) -> Vec<Event> {
        std::mem::take(&mut self.events)
    }

    pub fn keyframes(&self) -> &[Keyframe] {
        &self.keyframes
    }

    pub fn graph(&self) -> &Graph {
        &self.graph
    }

    /// Keyframes of the map proper (not of an island), with their poses.
    pub fn map_keyframes(&self) -> impl Iterator<Item = (Pose2, &Keyframe)> + '_ {
        let main = self.island.first().copied();
        self.keyframes
            .iter()
            .enumerate()
            .filter(move |(i, _)| Some(self.island[*i]) == main)
            .map(|(i, k)| (self.graph.nodes[i], k))
    }

    /// The map, rendered at `res` metres per cell.
    pub fn grid(&self, res: f64) -> Option<OccupancyGrid> {
        let kfs: Vec<_> = self.map_keyframes().collect();
        let main = self.main_island();
        let path: Vec<[Pose2; 2]> = self
            .graph
            .edges
            .iter()
            .filter(|e| {
                e.kind == EdgeKind::Odometry
                    && self.island[e.from] == main
                    && self.island[e.to] == main
            })
            .map(|e| [self.graph.nodes[e.from], self.graph.nodes[e.to]])
            .collect();
        OccupancyGrid::render(&kfs, &path, res, self.cfg.keyframe.footprint_m)
    }

    /// Stops in the map proper, and stops kept apart in islands.
    pub fn counts(&self) -> (usize, usize) {
        let main = self.main_island();
        let in_map = self.island.iter().filter(|&&i| i == main).count();
        (in_map, self.island.len() - in_map)
    }

    /// The robot's pose in the map now, when it knows it.
    pub fn pose(&self) -> Option<Pose2> {
        match self.loc {
            Loc::Tracking { map_from_odom } => self
                .history
                .latest()
                .map(|s| map_from_odom.compose(s.pose())),
            Loc::Lost { .. } => None,
        }
    }

    /// Where the robot is believed to be at `t_ns`, as known now: the movement interpolated to that instant, carried by the
    /// last correction. When lost it is the last correction still, a guess and no more. `None` before any movement.
    pub fn pose_at(&self, t_ns: u64) -> Option<Pose2> {
        let odom = self.history.at(t_ns).or_else(|| self.history.latest().map(Sample::pose))?;
        Some(self.guess.compose(odom))
    }

    /// The covariance of the place: odometry's doubt since a match last pinned it, in x, y and yaw.
    pub fn spread(&self) -> [[f64; 3]; 3] {
        let n = &self.cfg.odometry;
        let sxy = n.base_xy_m + n.along_per_m.max(n.across_per_m) * self.path_since_match;
        let syaw = n.base_yaw_rad + n.yaw_per_rad * self.turn_since_yaw + n.yaw_per_m * self.path_since_match;
        [[sxy * sxy, 0.0, 0.0], [0.0, sxy * sxy, 0.0], [0.0, 0.0, syaw * syaw]]
    }

    /// Counts up each time the whole net was put right.
    pub fn map_version(&self) -> u32 {
        self.map_version
    }

    pub fn lost(&self) -> Option<LostCause> {
        match self.loc {
            Loc::Lost { cause, .. } => Some(cause),
            Loc::Tracking { .. } => None,
        }
    }

    pub fn config(&self) -> &MapperConfig {
        &self.cfg
    }

    pub fn on_move(&mut self, s: Sample) {
        if let Some(prev) = self.last_odom
            && s.t_ns > prev.t_ns
        {
            let d = (s.x - prev.x).hypot(s.y - prev.y);
            let a = wrap(s.yaw - prev.yaw).abs();
            self.path += d;
            self.turn += a;
            self.path_since_match += d;
            self.turn_since_yaw += a;
            self.path_since_anchor += d;
        }
        self.last_odom = Some(s);
        self.history.push(s);
        self.drain_views();
        match self.cfg.policy {
            KeyframePolicy::Driving => self.drive_policy(s),
            KeyframePolicy::Stops => self.stop_policy(s),
        }
        if self.builder.as_ref().is_some_and(KeyframeBuilder::is_full) {
            self.close();
            self.open(s);
        }
    }

    /// A view of any sensor; it is voted into the open keyframe when the movement covers its instant.
    pub fn on_view(&mut self, v: View) {
        self.view_sigma = self.view_sigma.max(v.sigma_m);
        self.pending_views.push_back(v);
        // Bounded: views with no movement must not grow without end.
        while self.pending_views.len() > 64 {
            self.pending_views.pop_front();
        }
        self.drain_views();
    }

    /// The input has ended: close the keyframe still open.
    pub fn flush(&mut self) {
        if self.builder.is_some() {
            self.close();
        }
    }

    /// Driving: a keyframe is a stretch of path or turn. It stays open until it holds enough views to be kept, or a slow
    /// sensor would lose every short turn.
    fn drive_policy(&mut self, s: Sample) {
        let Some(b) = self.builder.as_ref() else {
            self.open(s);
            return;
        };
        if (self.path - self.builder_path >= self.cfg.drive_keyframe_m
            || self.turn - self.builder_turn >= self.cfg.drive_keyframe_rad)
            && b.n_frames() >= self.cfg.keyframe.min_frames
        {
            self.close();
            self.open(s);
        }
    }

    /// Stops: a keyframe is a stand. It opens after a moment of stillness and closes when the robot moves.
    fn stop_policy(&mut self, s: Sample) {
        let slow = self
            .history
            .recent_speed(500_000_000)
            .is_some_and(|(v, w)| v < self.cfg.still_speed_mps && w < self.cfg.still_turn_rps);
        if slow {
            let since = *self.still_since.get_or_insert(s.t_ns);
            if self.builder.is_none() && (s.t_ns - since) as f64 * 1e-9 >= self.cfg.settle_s {
                self.open(s);
            }
        } else {
            self.still_since = None;
            if self.builder.is_some() {
                self.close();
            }
        }
    }

    fn drain_views(&mut self) {
        while let Some(v) = self.pending_views.front() {
            let t = v.t_ns;
            match self.history.covers(t) {
                Coverage::Later => return,
                Coverage::Never => {
                    self.pending_views.pop_front();
                }
                Coverage::Now => {
                    let v = self.pending_views.pop_front().expect("front exists");
                    let (Some(pose), Some(b)) = (self.history.at(t), self.builder.as_mut()) else {
                        continue;
                    };
                    if t < b.t_start_ns() {
                        continue;
                    }
                    b.add(&self.projector.project(&v, pose));
                    if let Some((dir, len)) = straight(&self.cfg.walls, &v.points) {
                        self.seen.add(&self.cfg.walls, pose.yaw + dir, len);
                    }
                }
            }
        }
    }

    fn open(&mut self, s: Sample) {
        self.builder = Some(KeyframeBuilder::new(
            self.cfg.keyframe.clone(),
            s.pose(),
            s.t_ns,
        ));
        self.builder_path = self.path;
        self.builder_turn = self.turn;
    }

    fn close(&mut self) {
        let Some(mut b) = self.builder.take() else {
            return;
        };
        b.set_walls(std::mem::take(&mut self.seen).walls(&self.cfg.walls));
        let frames = b.n_frames();
        match b.finish(self.keyframes.len() as u32) {
            Some(kf) => self.place(kf),
            None => self.events.push(Event::Discarded { frames }),
        }
    }

    /// Track from `map_from_odom`: the map frame's relation to the odometry frame as the graph now has it.
    fn track_from(&mut self, map_from_odom: Pose2) {
        self.loc = Loc::Tracking { map_from_odom };
        self.guess = map_from_odom;
    }

    fn add_node(&mut self, kf: Keyframe, pose: Pose2, island: u32, fixed: bool) -> usize {
        let id = self.graph.add_node(pose, fixed);
        debug_assert_eq!(id, self.keyframes.len());
        let mut kf = kf;
        kf.id = id as u32;
        self.keyframes.push(kf);
        self.island.push(island);
        self.path_at.push(self.builder_path);
        self.turn_at.push(self.builder_turn);
        id
    }

    fn odometry_edge(&mut self, from: usize, to: usize) {
        let a = self.keyframes[from].odom;
        let b = self.keyframes[to].odom;
        let z = a.between(b);
        let path = (self.path_at[to] - self.path_at[from]).max(z.x.hypot(z.y));
        let turn = self.turn_at[to] - self.turn_at[from];
        // Between two stops the time that counts is the walk; while driving, it is the whole of
        // the keyframe's own stretch.
        let from_t = match self.cfg.policy {
            KeyframePolicy::Driving => self.keyframes[from].t_start_ns,
            KeyframePolicy::Stops => self.keyframes[from].t_end_ns,
        };
        let dt = (self.keyframes[to].t_start_ns.saturating_sub(from_t)) as f64 * 1e-9;
        let info = self.cfg.odometry.info(z, path, turn.max(z.yaw.abs()), dt);
        self.graph.add_edge(Edge {
            from,
            to,
            z,
            info,
            kind: EdgeKind::Odometry,
        });
    }

    /// Nodes of `island` near `at`, nearest first, excluding `skip`.
    fn nearby(
        &self,
        island: u32,
        at: Pose2,
        radius: f64,
        max: usize,
        skip: &dyn Fn(usize) -> bool,
    ) -> Vec<usize> {
        let mut v: Vec<(f64, usize)> = (0..self.keyframes.len())
            .filter(|&i| self.island[i] == island && !skip(i) && !self.keyframes[i].occ.is_empty())
            .map(|i| (self.graph.nodes[i].dist(at), i))
            .filter(|&(d, _)| d <= radius)
            .collect();
        v.sort_by(|a, b| a.0.total_cmp(&b.0).then(a.1.cmp(&b.1)));
        v.truncate(max);
        v.into_iter().map(|(_, i)| i).collect()
    }

    fn field_of(&self, nodes: &[usize]) -> Option<Field> {
        let set: Vec<(Pose2, &Keyframe)> = nodes
            .iter()
            .map(|&i| (self.graph.nodes[i], &self.keyframes[i]))
            .collect();
        // The wall's spread is the method's own (cell size, matching grid) and the views' noise, which they bring.
        let cfg = FieldConfig {
            sigma_m: self.cfg.field.sigma_m.hypot(self.view_sigma),
            ..self.cfg.field.clone()
        };
        Field::build(&cfg, &set, 0.5)
    }

    fn main_island(&self) -> u32 {
        self.island.first().copied().unwrap_or(0)
    }

    /// Place a finished keyframe.
    fn place(&mut self, kf: Keyframe) {
        let (frames, occ, free) = (kf.n_frames, kf.occ.len(), kf.free.len());
        let id = self.keyframes.len() as u32;
        match self.loc {
            Loc::Tracking { map_from_odom } => {
                if self.keyframes.is_empty() {
                    // The first stop ever: the map's origin.
                    let pose = map_from_odom.compose(kf.odom);
                    let n = self.add_node(kf, pose, 0, true);
                    self.chain = Some(n);
                    self.events.push(Event::Keyframe {
                        id,
                        frames,
                        occ,
                        free,
                        matched: None,
                    });
                    return;
                }
                self.track(kf, map_from_odom);
            }
            Loc::Lost { hint, .. } => self.search(kf, hint),
        }
    }

    fn track(&mut self, kf: Keyframe, map_from_odom: Pose2) {
        let (frames, occ, free) = (kf.n_frames, kf.occ.len(), kf.free.len());
        let predicted = map_from_odom.compose(kf.odom);
        let main = self.main_island();

        // The map around the prediction, and where in it this stop fits.
        let local = self.nearby(
            main,
            predicted,
            self.cfg.local_radius_m,
            self.cfg.local_max_keyframes,
            &|_| false,
        );
        // A window three odometry-σ wide since the last match that pinned each direction —
        // never narrower than a few times the precision a match can reach, or a flat direction
        // and a pinned one spread alike and the matcher cannot tell them apart.
        let noise = &self.cfg.odometry;
        let sxy =
            noise.base_xy_m + noise.along_per_m.max(noise.across_per_m) * self.path_since_match;
        let dt_yaw = if self.t_yaw_ns == 0 {
            0.0
        } else {
            kf.t_start_ns.saturating_sub(self.t_yaw_ns) as f64 * 1e-9
        };
        let syaw = noise.base_yaw_rad
            + noise.yaw_per_rad * self.turn_since_yaw
            + noise.yaw_per_s * dt_yaw
            + noise.yaw_per_m * self.path_since_match;
        let win = Window {
            center: predicted,
            half_xy: (3.0 * sxy)
                .clamp(self.cfg.track_min_xy_m, self.cfg.track_max_xy_m),
            half_yaw: (3.0 * syaw)
                .clamp(self.cfg.track_min_yaw_rad, self.cfg.track_max_yaw_rad),
            step_yaw: 1f64.to_radians(),
        };
        let m = self
            .field_of(&local)
            .and_then(|f| match_local(&f, &kf, win, &self.cfg.matcher).map(|m| (m, f)));

        let good = m.as_ref().is_some_and(|(m, _)| {
            m.n_points >= self.cfg.min_match_points
                && m.known_frac >= self.cfg.min_known_frac
                && m.hit_frac >= self.cfg.min_hit_frac
                && m.conflict_frac <= self.cfg.max_conflict
                && m.rank > 0
                && {
                    let c = predicted.between(m.pose);
                    c.x.hypot(c.y) <= self.cfg.track_max_correction_m
                        && c.yaw.abs() <= self.cfg.track_max_correction_rad
                }
        });
        let contradicts = m.as_ref().is_some_and(|(m, _)| contradicts(&self.cfg, m));

        if contradicts {
            self.contradictions += 1;
            if self.contradictions >= 2 {
                // Two stops in a row disagree with the map: the pose is wrong, not the map.
                self.contradictions = 0;
                self.last_pose = Some(predicted);
                if self.since_full > 0 {
                    self.optimize();
                }
                self.guess = map_from_odom;
                self.loc = Loc::Lost {
                    cause: LostCause::Contradiction,
                    hint: self.reach_hint(),
                };
                self.lost_keyframes = 0;
                self.chain = None;
                self.pending_loop = None;
                self.events.push(Event::Lost {
                    cause: LostCause::Contradiction,
                });
                // Both suspects start the island; neither touches the map.
                if let Some(prev) = self.suspect.take() {
                    self.search(prev, self.hint());
                }
                self.search(kf, self.hint());
                return;
            }
            self.suspect = Some(kf);
            return;
        }
        self.contradictions = 0;
        if let Some(prev) = self.suspect.take() {
            // One bad stop, then a good one: the first was a person in front of the sensor or a
            // moved chair. Keep it, chained, unmatched.
            let p = map_from_odom.compose(prev.odom);
            let n = self.add_node(prev, p, main, false);
            self.link(n);
            self.chain = Some(n);
        }

        let matched = m.as_ref().map(|(m, _)| MatchSummary {
            accepted: good,
            rank: m.rank,
            correction: predicted.between(m.pose),
            hit_frac: m.hit_frac,
            known_frac: m.known_frac,
            conflict_frac: m.conflict_frac,
            n_points: m.n_points,
            sigma: [
                m.cov[0][0].sqrt(),
                m.cov[1][1].sqrt(),
                m.cov[2][2].sqrt().to_degrees(),
            ],
        });
        // A believed stop at a place the map already has: its pose stays in the graph — the match
        // and the odometry through it, exactly as for any stop — but not its scan.
        let covered_by = match m.as_ref() {
            Some((mm, _))
                if good
                    && mm.rank == 3
                    && mm.hit_frac >= self.cfg.cover_min_hit_frac
                    && mm.conflict_frac <= self.cfg.cover_max_conflict =>
            {
                self.covering(main, mm.pose, &kf)
            }
            _ => None,
        };
        let mut kf = kf;
        if covered_by.is_some() {
            kf.occ.clear();
            kf.free.clear();
            kf.span_rad = 0.0;
        }
        // A stop whose match is not believed, where the map already has two views: its scan would
        // only be placed where odometry guesses. Odometry carries on past it.
        if !good
            && self.chain.is_some()
            && let Some(by) = self.covering(main, predicted, &kf)
        {
            self.events.push(Event::Covered {
                by,
                frames,
                matched,
            });
            return;
        }

        let node = self.add_node(kf, predicted, main, false);
        self.link(node);
        self.chain = Some(node);

        self.tie_walls(node);
        if let (true, Some((m, _))) = (good, m.as_ref()) {
            let r = local[0];
            let z = self.graph.nodes[r].between(m.pose);
            self.graph.add_edge(Edge {
                from: r,
                to: node,
                z,
                info: info_in_frame(&m.info, m.pose.yaw),
                kind: EdgeKind::Match,
            });
            self.note_pinned(&m.info, self.keyframes[node].t_end_ns);
        }
        match covered_by {
            Some(by) => self.events.push(Event::Covered {
                by,
                frames,
                matched,
            }),
            None => self.events.push(Event::Keyframe {
                id: node as u32,
                frames,
                occ,
                free,
                matched,
            }),
        }

        if covered_by.is_none() && self.try_loop(node, &local) {
            self.optimize();
        } else {
            self.optimize_near(node);
        }
        if let Loc::Tracking { .. } = self.loc {
            self.track_from(self.graph.nodes[node].compose(self.keyframes[node].odom.inverse()));
        }
    }

    /// Start the map over from `keep` (keyframes of one island, in order; none for an empty map),
    /// tracking from where the robot is. Island poses live in the odometry frame, so the new map's
    /// frame is the odometry frame.
    fn restart_with(&mut self, keep: &[usize]) {
        let dropped = self.keyframes.len() - keep.len();
        let mut new_of = vec![usize::MAX; self.keyframes.len()];
        for (k, &i) in keep.iter().enumerate() {
            new_of[i] = k;
        }
        let keyframes: Vec<Keyframe> = keep
            .iter()
            .enumerate()
            .map(|(k, &i)| {
                let mut kf = self.keyframes[i].clone();
                kf.id = k as u32;
                kf
            })
            .collect();
        let mut graph = Graph::default();
        for (k, &i) in keep.iter().enumerate() {
            graph.add_node(self.graph.nodes[i], k == 0);
        }
        for e in &self.graph.edges {
            if new_of[e.from] != usize::MAX && new_of[e.to] != usize::MAX {
                let mut e = e.clone();
                e.from = new_of[e.from];
                e.to = new_of[e.to];
                graph.add_edge(e);
            }
        }
        self.path_at = keep.iter().map(|&i| self.path_at[i]).collect();
        self.turn_at = keep.iter().map(|&i| self.turn_at[i]).collect();
        self.island = vec![0; keep.len()];
        self.next_island = 1;
        self.keyframes = keyframes;
        self.graph = graph;
        self.chain = self
            .chain
            .and_then(|c| (new_of[c] != usize::MAX).then_some(new_of[c]));
        self.suspect = None;
        self.pending_loop = None;
        self.pending_reloc.clear();
        self.contradictions = 0;
        self.lost_keyframes = 0;
        self.since_full = 0;
        self.track_from(Pose2::IDENTITY);
        self.map_version += 1;
        self.events.push(Event::MapRestarted {
            dropped,
            kept: keep.len(),
        });
    }

    fn hint(&self) -> Hint {
        match self.loc {
            Loc::Lost { hint, .. } => hint,
            Loc::Tracking { .. } => Hint::None,
        }
    }

    /// Where a robot that lost itself can be: where it was last sure, carried by the wheels, within as far as they can have
    /// taken it since. A robot that is somewhere else than that was carried, and the wheels do not know.
    fn reach_hint(&self) -> Hint {
        let n = &self.cfg.odometry;
        let sxy = n.base_xy_m + n.along_per_m.max(n.across_per_m) * self.path_since_match;
        let syaw = n.base_yaw_rad
            + n.yaw_per_rad * self.turn_since_yaw
            + n.yaw_per_m * self.path_since_match;
        Hint::Pose {
            map_from_odom: self.guess,
            xy_tol: (self.cfg.lost_reach_sigmas * sxy).max(self.cfg.lost_reach_min_m),
            yaw_tol: (self.cfg.lost_reach_sigmas * syaw).max(self.cfg.track_min_yaw_rad),
        }
    }

    /// The stop and the few before it in the same island, as one scan in its frame.
    fn composite(&self, node: usize) -> Keyframe {
        let isl = self.island[node];
        let base = self.graph.nodes[node];
        let others: Vec<(Pose2, &Keyframe)> = (0..node)
            .rev()
            .filter(|&i| self.island[i] == isl)
            .take(self.cfg.composite_keyframes.saturating_sub(1))
            .map(|i| (base.between(self.graph.nodes[i]), &self.keyframes[i]))
            .collect();
        self.keyframes[node].composite(&others)
    }

    fn wide_ok(&self, m: &MatchResult, margin: f64, span: f64, half_yaw: f64) -> bool {
        self.wide_refusal(m, margin, span, half_yaw).is_none()
    }

    /// The first gate a wide match fails, said with its numbers — `None` when it passes them all.
    fn wide_refusal(
        &self,
        m: &MatchResult,
        margin: f64,
        span: f64,
        half_yaw: f64,
    ) -> Option<String> {
        let c = &self.cfg;
        if span < c.wide_min_span_rad {
            return Some(format!(
                "the stops see too little: {:.0}° < {:.0}°",
                span.to_degrees(),
                c.wide_min_span_rad.to_degrees()
            ));
        }
        if m.n_points < c.min_match_points {
            return Some(format!(
                "too few obstacles: {} < {}",
                m.n_points, c.min_match_points
            ));
        }
        // Pinned in absolute terms: a whole-map search can find the right place to a few centimetres and still be refused
        // because the scan alone did not narrow the heading to 40 % of a wide window, a heading the gyro had kept.
        let (xy_vals, _) = crate::matcher::eigen_sym3([
            [m.cov[0][0], m.cov[0][1], 0.0],
            [m.cov[1][0], m.cov[1][1], 0.0],
            [0.0, 0.0, 0.0],
        ]);
        let sxy = xy_vals.iter().cloned().fold(0.0, f64::max).sqrt();
        if sxy > c.reloc_max_sigma_xy_m {
            return Some(format!("position not pinned: ±{:.0} cm", 100.0 * sxy));
        }
        let syaw = m.cov[2][2].sqrt();
        if syaw > c.reloc_max_sigma_yaw_rad && half_yaw > c.reloc_yaw_prior_rad {
            return Some(format!(
                "heading not pinned: ±{:.1}° in a ±{:.0}° window",
                syaw.to_degrees(),
                half_yaw.to_degrees()
            ));
        }
        if m.hit_frac < c.wide_min_hit_frac {
            return Some(format!(
                "fits poorly: {:.0}% on walls < {:.0}%",
                100.0 * m.hit_frac,
                100.0 * c.wide_min_hit_frac
            ));
        }
        if m.known_frac < c.min_known_frac {
            return Some(format!(
                "mostly off the map: {:.0}% known",
                100.0 * m.known_frac
            ));
        }
        if m.conflict_frac > c.max_conflict {
            return Some(format!(
                "contradicts seen floor: {:.0}%",
                100.0 * m.conflict_frac
            ));
        }
        if margin < c.wide_min_margin {
            return Some(format!(
                "ambiguous: margin {margin:.1} < {:.1}",
                c.wide_min_margin
            ));
        }
        None
    }

    fn agrees(&self, a: Pose2, b: Pose2) -> bool {
        a.dist(b) <= self.cfg.agree_m && wrap(a.yaw - b.yaw).abs() <= self.cfg.agree_rad
    }

    /// True when it closed a loop.
    fn try_loop(&mut self, node: usize, local: &[usize]) -> bool {
        let main = self.main_island();
        let here = self.path_at[node];
        let min_gap = self.cfg.loop_min_path_m;
        let radius = (self.cfg.loop_base_m + self.cfg.loop_per_m * self.path_since_anchor)
            .min(self.cfg.loop_max_m);
        let predicted = self.graph.nodes[node];
        let far_back =
            |i: usize| here - self.path_at[i] < min_gap || i == node || local.contains(&i);
        let cands = self.nearby(main, predicted, radius + 1.5, 24, &far_back);
        if cands.is_empty() {
            self.pending_loop = None;
            return false;
        }
        let Some(field) = self.field_of(&cands) else {
            return false;
        };
        let scan = self.composite(node);
        let win = Window {
            center: predicted,
            half_xy: radius,
            half_yaw: self.cfg.loop_half_yaw_rad,
            step_yaw: 2f64.to_radians(),
        };
        let Some(w) = match_wide(&field, &scan, win, self.cfg.wide_min_margin, &self.cfg.matcher) else {
            return false;
        };
        if !self.wide_ok(&w.best, w.margin, scan.span_rad, self.cfg.loop_half_yaw_rad) {
            self.pending_loop = None;
            return false;
        }
        let implied = w.best.pose.compose(self.keyframes[node].odom.inverse());
        let ref_node = cands[0];
        let this = Pending {
            node,
            m: w.best,
            implied,
            ref_node,
        };
        match self.pending_loop.take() {
            Some(prev) if self.agrees(prev.implied, implied) => {
                for p in [&prev, &this] {
                    let z = self.graph.nodes[p.ref_node].between(p.m.pose);
                    self.graph.add_edge(Edge {
                        from: p.ref_node,
                        to: p.node,
                        z,
                        info: info_in_frame(&p.m.info, p.m.pose.yaw),
                        kind: EdgeKind::Loop,
                    });
                }
                self.path_since_anchor = 0.0;
                self.events.push(Event::LoopClosed {
                    from: ref_node,
                    to: node,
                    correction: self.graph.nodes[node].between(this.m.pose),
                });
                true
            }
            _ => {
                self.pending_loop = Some(this);
                false
            }
        }
    }

    /// Re-solve the whole graph.
    fn optimize(&mut self) {
        self.since_full = 0;
        let before = self.graph.nodes.clone();
        self.optimize_from(0);
        let most_m = before
            .iter()
            .zip(&self.graph.nodes)
            .map(|(a, b)| a.dist(*b))
            .fold(0.0, f64::max);
        if most_m >= PUT_RIGHT_MIN_M {
            self.map_version += 1;
            self.events.push(Event::PutRight {
                most_m,
                map: self.map_version,
            });
        }
    }

    /// Re-solve the newest keyframes up to `node`, holding the rest — or the whole graph, when
    /// it has not been for `full_optimize_every` stops.
    fn optimize_near(&mut self, node: usize) {
        self.since_full += 1;
        if self.since_full >= self.cfg.full_optimize_every {
            self.optimize();
            return;
        }
        let k = self.cfg.local_optimize_keyframes.max(1);
        self.optimize_from((node + 1).saturating_sub(k));
    }

    /// Optimize the nodes from `first` on.
    fn optimize_from(&mut self, first: usize) {
        let Some(r) = self.graph.optimize_only(&self.cfg.graph, |i| i >= first) else {
            return;
        };
        if r.outliers.is_empty() {
            return;
        }
        let mut removed = Vec::new();
        for &i in r.outliers.iter().rev() {
            let e = self.graph.edges.remove(i);
            removed.push(e.kind);
            self.events.push(Event::EdgeRejected {
                kind: e.kind,
                from: e.from,
                to: e.to,
            });
        }
        self.repair_components();
        // A closure taken back had bent the map as far as it reached, not only the newest keyframes.
        let bent = removed.iter().any(|k| matches!(k, EdgeKind::Loop | EdgeKind::Relocalize));
        self.graph.optimize_only(&self.cfg.graph, |i| bent || i >= first);
    }

    /// Tie the heading of `node` to those of earlier keyframes that saw a wall run the way one of its own does.
    fn tie_walls(&mut self, node: usize) {
        let yaw = |i: usize| self.graph.nodes[i].yaw;
        let mut edges = Vec::new();
        for &a in &self.keyframes[node].walls {
            let before: Vec<(usize, f64)> = (0..node)
                .filter(|&i| self.island[i] == self.island[node])
                .flat_map(|i| self.keyframes[i].walls.iter().map(move |&b| (i, b)))
                .collect();
            let off: Vec<f64> = before.iter().map(|&(i, b)| half_turn(yaw(i) + b - yaw(node) - a)).collect();
            for (i, b) in ties(&self.cfg.walls, &off).into_iter().map(|k| before[k]) {
                let now = self.graph.nodes[i].between(self.graph.nodes[node]);
                let mut info = [[0.0; 3]; 3];
                info[2][2] = self.cfg.walls.sigma_rad.powi(-2);
                edges.push(Edge {
                    from: i,
                    to: node,
                    z: Pose2::new(now.x, now.y, now.yaw + half_turn(b - a - now.yaw)),
                    info,
                    kind: EdgeKind::Wall,
                });
            }
        }
        for e in edges {
            self.graph.add_edge(e);
        }
    }

    /// Chain a new node to the last one by odometry, if the chain is unbroken.
    fn link(&mut self, node: usize) {
        if let Some(c) = self.chain {
            self.odometry_edge(c, node);
        }
    }

    /// Restart each direction's uncertainty that a match pinned: both translation directions for
    /// the position, the heading for the yaw.
    fn note_pinned(&mut self, info: &Mat3, t_end_ns: u64) {
        let (xy_vals, _) = crate::matcher::eigen_sym3([
            [info[0][0], info[0][1], 0.0],
            [info[1][0], info[1][1], 0.0],
            [0.0, 0.0, 1.0],
        ]);
        let pinned_xy = 1.0 / (2.0 * self.cfg.track_min_xy_m / 3.0).powi(2);
        if xy_vals[0].min(xy_vals[1]) > pinned_xy {
            self.path_since_match = 0.0;
        }
        if info[2][2] > 1.0 / (self.cfg.track_min_yaw_rad / 3.0).powi(2) {
            self.turn_since_yaw = 0.0;
            self.t_yaw_ns = t_end_ns;
        }
    }

    /// The map keyframe that already covers a stop matched at `at`, if one does: it stood close,
    /// facing the same way, and saw at least about as much.
    fn covering(&self, main: u32, at: Pose2, kf: &Keyframe) -> Option<usize> {
        let mut by: Vec<(f64, usize)> = (0..self.keyframes.len())
            .filter(|&i| self.island[i] == main && !self.keyframes[i].occ.is_empty())
            .filter(|&i| {
                let p = self.graph.nodes[i];
                let k = &self.keyframes[i];
                p.dist(at) <= self.cfg.cover_xy_m
                    && wrap(p.yaw - at.yaw).abs() <= self.cfg.cover_yaw_rad
                    && k.span_rad >= 0.8 * kf.span_rad
                    && k.occ.len() >= kf.occ.len() / 2
            })
            .map(|i| (self.graph.nodes[i].dist(at), i))
            .collect();
        if by.len() < self.cfg.cover_min_keyframes.max(1) {
            return None;
        }
        // They must have seen about as much as this stop (a fifth less is scan-to-scan noise): a
        // stop that sees clearly more than the map has there is kept.
        let seen: usize = by
            .iter()
            .map(|&(_, i)| self.keyframes[i].occ.len())
            .max()
            .unwrap_or(0);
        if 5 * seen < 4 * kf.occ.len() {
            return None;
        }
        by.sort_by(|a, b| a.0.total_cmp(&b.0));
        Some(by[0].1)
    }

    /// After edges are removed, make every connected piece of the graph an island with its own
    /// fixed node again. A piece with no fixed node has no position — the solver's system is
    /// singular there — and a piece no longer connected to node 0 is no longer the map. If the
    /// robot's own chain fell off the map, it is lost.
    fn repair_components(&mut self) {
        let n = self.keyframes.len();
        let mut parent: Vec<usize> = (0..n).collect();
        fn root(p: &mut [usize], mut i: usize) -> usize {
            while p[i] != i {
                p[i] = p[p[i]];
                i = p[i];
            }
            i
        }
        for e in &self.graph.edges {
            let (a, b) = (root(&mut parent, e.from), root(&mut parent, e.to));
            if a != b {
                parent[a.max(b)] = a.min(b);
            }
        }
        let main_root = root(&mut parent, 0);
        let main = self.main_island();
        let mut seen: Vec<Option<u32>> = vec![None; n];
        for i in 0..n {
            let r = root(&mut parent, i);
            if r == main_root {
                if self.island[i] != main {
                    self.island[i] = main;
                }
                continue;
            }
            let isl = match seen[r] {
                Some(isl) => isl,
                None => {
                    let isl = if self.island[r] == main {
                        let isl = self.next_island;
                        self.next_island += 1;
                        isl
                    } else {
                        self.island[r]
                    };
                    seen[r] = Some(isl);
                    // The piece's oldest node holds it still.
                    self.graph.fixed[r] = true;
                    isl
                }
            };
            self.island[i] = isl;
        }
        if let (Some(c), Loc::Tracking { .. }) = (self.chain, self.loc)
            && self.island[c] != main
        {
            self.loc = Loc::Lost {
                cause: LostCause::Contradiction,
                hint: self.reach_hint(),
            };
            self.lost_keyframes = 0;
            self.events.push(Event::Lost {
                cause: LostCause::Contradiction,
            });
        }
    }

    /// A stop while lost: add it to the island, then look for the island in the map.
    fn search(&mut self, kf: Keyframe, hint: Hint) {
        if self.counts().0 < self.cfg.min_map_keyframes {
            // Too little mapped to be recognised: start over here, this stop first. Decided at
            // the first keyframe while lost, not when it went lost.
            self.restart_with(&[]);
            self.place(kf);
            return;
        }
        let (frames, occ, free) = (kf.n_frames, kf.occ.len(), kf.free.len());
        let isl = match self.chain {
            Some(c) => self.island[c],
            None => {
                let i = self.next_island;
                self.next_island += 1;
                i
            }
        };
        // Island poses live in the island's own frame, which is the odometry frame.
        let pose = kf.odom;
        let first_of_island = self.chain.is_none();
        let node = self.add_node(kf, pose, isl, first_of_island);
        if let Some(c) = self.chain {
            self.odometry_edge(c, node);
        }
        self.chain = Some(node);
        self.lost_keyframes += 1;
        let in_island = self.island.iter().filter(|&&i| i == isl).count();
        if in_island >= self.cfg.island_takeover_keyframes && in_island >= 2 * self.counts().0 {
            // Somewhere the map does not know, for long enough: this is the map now.
            let keep: Vec<usize> = (0..self.keyframes.len())
                .filter(|&i| self.island[i] == isl)
                .collect();
            self.restart_with(&keep);
            self.events.push(Event::Keyframe {
                id: self.chain.expect("the island's newest node") as u32,
                frames,
                occ,
                free,
                matched: None,
            });
            return;
        }
        self.events.push(Event::Keyframe {
            id: node as u32,
            frames,
            occ,
            free,
            matched: None,
        });

        let main = self.main_island();
        let scan = self.composite(node);
        let odom = self.keyframes[node].odom;
        // Where to look, from the hint.
        let all: Vec<usize> = (0..self.keyframes.len())
            .filter(|&i| self.island[i] == main && !self.keyframes[i].occ.is_empty())
            .collect();
        if all.is_empty() {
            return;
        }
        // A robot lost by contradiction is looked for only where its wheels can have taken it since it was last sure, and
        // the reach grows with the path driven: two agreeing views of a place metres away are not evidence enough to jump.
        let hints = match hint {
            Hint::Pose { .. } => vec![self.reach_hint()],
            // From a saved home the robot may have been moved while off: where it was parked first, then anywhere.
            Hint::Parked { .. } => vec![hint, Hint::None],
            h => vec![h],
        };
        for h in hints {
            if self.search_once(node, isl, h, &scan, odom, main, &all) {
                break;
            }
        }
    }

    /// One search of the map for `node`'s scan under one hint. True when it produced a candidate
    /// (or joined the map), false when it found nothing or a gate refused it.
    #[allow(clippy::too_many_arguments)]
    fn search_once(
        &mut self,
        node: usize,
        isl: u32,
        hint: Hint,
        scan: &Keyframe,
        odom: Pose2,
        main: u32,
        all: &[usize],
    ) -> bool {
        let scope = match hint {
            Hint::Pose { .. } => "nearby",
            Hint::Parked { .. } => "parked",
            _ => "anywhere",
        };
        let (center, half_xy, half_yaw, nodes) = match hint {
            Hint::Pose {
                map_from_odom,
                xy_tol,
                yaw_tol,
            } => {
                let c = map_from_odom.compose(odom);
                (
                    c,
                    xy_tol,
                    yaw_tol,
                    self.nearby(main, c, xy_tol + self.cfg.local_radius_m, 32, &|_| false),
                )
            }
            Hint::Parked {
                pose,
                xy_tol,
                yaw_tol,
            } => {
                // Parked is where the first keyframe of the island stood, if the robot was not moved while it was off. A later
                // keyframe is carried from there by the wheels, within as far as they can have taken it.
                let first = self.island.iter().position(|&i| i == isl).unwrap_or(node);
                let c = pose.compose(self.keyframes[first].odom.inverse()).compose(odom);
                let n = &self.cfg.odometry;
                let driven = (self.path_at[node] - self.path_at[first]).max(0.0);
                let xy = xy_tol + self.cfg.lost_reach_sigmas * n.along_per_m.max(n.across_per_m) * driven;
                (c, xy, yaw_tol, self.nearby(main, c, xy + self.cfg.local_radius_m, 32, &|_| false))
            }
            Hint::None => {
                let (c, half) = self.map_extent(all);
                (
                    Pose2::new(c[0], c[1], 0.0),
                    half,
                    std::f64::consts::PI,
                    all.to_vec(),
                )
            }
        };
        let searched = |found: Option<Pose2>, outcome: String| Event::Searched {
            node,
            scope,
            half_xy,
            half_yaw,
            found,
            outcome,
        };
        let Some(field) = self.field_of(&nodes) else {
            self.events
                .push(searched(None, "no mapped obstacles near the hint".into()));
            return false;
        };
        let win = Window {
            center,
            half_xy,
            half_yaw,
            step_yaw: 2f64.to_radians(),
        };
        let Some(w) = match_wide(&field, scan, win, self.cfg.wide_min_margin, &self.cfg.matcher) else {
            self.events
                .push(searched(None, "this stop saw no obstacles".into()));
            return false;
        };
        // The hypotheses this stop offers. A clear answer is one. An answer refused only for
        // ambiguity is the best place and its rivals within the margin that pass every other
        // gate: the stop cannot choose, but a later stop that agrees with exactly one of them
        // can. (Measured on the ground-truth session: right answers refused as ambiguous at two
        // stops in a row, 30 s of being lost that their agreement would have ended.)
        let span = scan.span_rad;
        let refusal = self.wide_refusal(&w.best, w.margin, span, half_yaw);
        let mut hyps: Vec<MatchResult> = Vec::new();
        if refusal.is_none() {
            hyps.push(w.best.clone());
        } else if self
            .wide_refusal(&w.best, f64::INFINITY, span, half_yaw)
            .is_none()
        {
            hyps.push(w.best.clone());
            for (margin, r) in &w.rivals {
                if *margin < self.cfg.wide_min_margin
                    && self
                        .wide_refusal(r, f64::INFINITY, span, half_yaw)
                        .is_none()
                {
                    hyps.push(r.clone());
                }
            }
        }
        if hyps.is_empty() {
            let why = refusal.unwrap_or_default();
            self.events
                .push(searched(Some(w.best.pose), format!("refused — {why}")));
            // An undecided keyframe is not evidence against the candidates before it: they stay for a later one to confirm.
            return false;
        }
        let these: Vec<Pending> = hyps
            .into_iter()
            .map(|m| Pending {
                node,
                implied: m.pose.compose(odom.inverse()),
                ref_node: self.nearby(main, m.pose, f64::INFINITY, 1, &|_| false)[0],
                m,
            })
            .collect();
        let found = Some(these[0].m.pose);
        // Candidates from another island describe another odometry frame: drop them.
        self.pending_reloc.retain(|p| self.island[p.node] == isl);
        // Which of this stop's hypotheses an earlier stop agrees with.
        let mut agreeing: Vec<(usize, usize)> = Vec::new();
        for (h, this) in these.iter().enumerate() {
            for (i, p) in self.pending_reloc.iter().enumerate() {
                if p.node != node && self.agrees(p.implied, this.implied) {
                    agreeing.push((h, i));
                }
            }
        }
        let mut hs: Vec<usize> = agreeing.iter().map(|&(h, _)| h).collect();
        hs.dedup();
        if hs.len() == 1 {
            let (h, i) = *agreeing.iter().rev().find(|&&(h, _)| h == hs[0]).unwrap();
            let prev = self.pending_reloc.remove(i);
            let this = these.into_iter().nth(h).unwrap();
            let implied = this.implied;
            self.pending_reloc.clear();
            self.events.push(searched(
                Some(this.m.pose),
                format!(
                    "agrees with the stop {} back — joining the map",
                    node.saturating_sub(prev.node)
                ),
            ));
            self.join(isl, implied, &[prev, this]);
        } else {
            let k = these.len();
            let margin = w.margin;
            let outcome = if hs.len() > 1 {
                format!(
                    "{} of its {k} places agree with earlier stops — still ambiguous",
                    hs.len()
                )
            } else if k > 1 {
                format!(
                    "ambiguous between {k} places (margin {margin:.1}) — a later stop must pick one"
                )
            } else {
                format!("candidate (margin {margin:.1}) — a later stop must agree")
            };
            self.events.push(searched(found, outcome));
            self.pending_reloc.extend(these);
            // Keep the hypotheses of the last few stops.
            let mut nodes: Vec<usize> = self.pending_reloc.iter().map(|p| p.node).collect();
            nodes.dedup();
            if nodes.len() > self.cfg.reloc_candidates {
                let oldest = nodes[nodes.len() - self.cfg.reloc_candidates];
                self.pending_reloc.retain(|p| p.node >= oldest);
            }
        }
        true
    }

    fn map_extent(&self, nodes: &[usize]) -> ([f64; 2], f64) {
        let (mut lo, mut hi) = ([f64::INFINITY; 2], [f64::NEG_INFINITY; 2]);
        for &i in nodes {
            let p = self.graph.nodes[i];
            lo = [lo[0].min(p.x), lo[1].min(p.y)];
            hi = [hi[0].max(p.x), hi[1].max(p.y)];
        }
        let half = 0.5 * (hi[0] - lo[0]).max(hi[1] - lo[1]) + 1.0;
        ([0.5 * (lo[0] + hi[0]), 0.5 * (lo[1] + hi[1])], half)
    }

    /// Attach an island to the map: move its nodes into the map frame, link the matched stops,
    /// and resume tracking from its newest stop.
    fn join(&mut self, isl: u32, map_from_island: Pose2, matches: &[Pending]) {
        let main = self.main_island();
        let before = (self.graph.clone(), self.island.clone());
        for i in 0..self.keyframes.len() {
            if self.island[i] == isl {
                self.island[i] = main;
                self.graph.nodes[i] = map_from_island.compose(self.graph.nodes[i]);
                self.graph.fixed[i] = false;
            }
        }
        for p in matches {
            let z = self.graph.nodes[p.ref_node].between(p.m.pose);
            self.graph.add_edge(Edge {
                from: p.ref_node,
                to: p.node,
                z,
                info: info_in_frame(&p.m.info, p.m.pose.yaw),
                kind: EdgeKind::Relocalize,
            });
        }
        let node = matches.last().expect("two matches").node;
        self.optimize();
        if self.island[node] != main {
            // The optimized map refused the match edges: not relocalized after all, and everything lies where it lay.
            (self.graph, self.island) = before;
            return;
        }
        let pose = self.graph.nodes[node];
        self.track_from(pose.compose(self.keyframes[node].odom.inverse()));
        self.path_since_match = 0.0;
        self.turn_since_yaw = 0.0;
        self.t_yaw_ns = self.keyframes[node].t_end_ns;
        self.path_since_anchor = 0.0;
        self.events.push(Event::Relocalized {
            node,
            pose,
            after_keyframes: self.lost_keyframes,
        });
        self.lost_keyframes = 0;
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    fn matched(known: f64, hit: f64, conflict: f64) -> MatchResult {
        MatchResult {
            pose: Pose2::IDENTITY,
            cov: [[0.0; 3]; 3],
            info: [[0.0; 3]; 3],
            rank: 3,
            mean_ll: 0.0,
            hit_frac: hit,
            known_frac: known,
            conflict_frac: conflict,
            n_points: 60,
        }
    }

    #[test]
    fn a_wall_the_map_has_not_seen_beside_floor_it_has_is_not_a_contradiction() {
        // A new wall, round a corner the map has only seen the floor of: its points land on cells the map knows (the floor
        // beside it) and on no mapped wall, and on no floor seen clear. That is the map growing, not the pose being wrong.
        let new_wall = matched(0.6, 0.05, 0.0);
        assert!(!contradicts(&MapperConfig::default(), &new_wall));
    }

    #[test]
    fn points_on_floor_the_map_saw_clear_are_a_contradiction() {
        let through = matched(0.8, 0.2, 0.5);
        assert!(contradicts(&MapperConfig::default(), &through));
        // ...and a few of them are not.
        let few = matched(0.8, 0.6, 0.1);
        assert!(!contradicts(&MapperConfig::default(), &few));
    }
}
