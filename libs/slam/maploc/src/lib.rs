// From Pollen's microduck maploc at 094d4bb4, Apache-2.0, changed by us.
//! Mapping and localization from the views of any distance sensor and the movement of any robot (RFC-0069).
//!
//! A robot's wheels and gyro say how far it moved; its sensors say what they met. Places are kept while driving, or at stops;
//! each is voted into one rigid keyframe, odometry links consecutive keyframes with an uncertainty that grows with what was
//! driven, and scan matching adds edges only in the directions a scan actually pins. The map is rendered from keyframes at
//! their optimized poses, never inked once and kept.
//!
//!   input    movement and views, and the history that lets a view meet the movement of its own instant
//!   project  a view into obstacles and free floor, by height
//!   keyframe a stretch of views voted into one local scan
//!   field    a map region prepared for scoring a scan
//!   matcher  correlative search with a per-direction covariance
//!   graph    the pose graph, sparse Levenberg-Marquardt with a robust kernel
//!   mapper   the loop: keyframes, tracking, loop closure, losing and finding itself, islands
//!   grid     the occupancy grid a planner or a viewer reads
//!   line     the line's messages, as the program reads and writes them
//!   sim      a synthetic world with ground truth, for the tests

// The graph, field and matcher kernels index matrices and grids on purpose: the loops mirror the maths they implement
// (H[r][c], row-major sweeps), and iterator rewrites of numeric kernels hide the indices the comments speak in.
#![allow(clippy::needless_range_loop)]
pub mod field;
pub mod graph;
pub mod grid;
pub mod input;
pub mod keyframe;
pub mod line;
pub mod mapper;
pub mod matcher;
pub mod project;
pub mod se2;
pub mod sim;
pub mod walls;
