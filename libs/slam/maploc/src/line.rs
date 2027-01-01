//! The line (RFC-0069 section 4), as this program speaks it: one JSON object a line, its `is` naming the kind. In: `start`,
//! `moved`, `view`, `ask`. Out: one `answer` for each view, one `map` or `home` for each `ask`. The python side
//! (`libs/slam/src/slam/line.py`) is the line's definition; this reads and writes the same words.
//!
//! All lengths are metres, all angles radians, all times the sender's nanoseconds; nothing here reads a clock. The mapper's
//! frame begins where the robot stood at the first movement.

use serde::Deserialize;
use serde_json::{Value, json};

use crate::grid::Cell;
use crate::input::{Sample, View};
use crate::mapper::{Event, Mapper, MapperConfig, SESSION_VERSION, Session};
use crate::se2::{Pose2, wrap};

pub const VERSION: u64 = 1;
const NAME: &str = "maploc";
/// A keyframe that moved less than this lies where it was told to.
const STAND_M: f64 = 0.002;
const STAND_RAD: f64 = 0.001;

#[derive(Debug, Deserialize)]
struct Start {
    along_per_m: f64,
    turn_per_rad: f64,
    #[serde(default)]
    turn_per_m: f64,
    #[serde(default)]
    turn_per_s: f64,
    #[serde(default)]
    home: Option<Value>,
    #[serde(default = "one")]
    version: u64,
}

fn one() -> u64 {
    VERSION
}

#[derive(Debug, Deserialize)]
#[serde(tag = "is", rename_all = "snake_case")]
enum In {
    Start(Start),
    Moved(Sample),
    View(View),
    Ask { what: String },
}

/// The program's state: nothing before a start, a mapper after it.
pub struct Line {
    cfg: MapperConfig,
    mapper: Option<Mapper>,
    first: Option<Pose2>,
    events: Vec<Value>,
    t_ns: u64,
    /// The keyframes' places as last told: told again when one is new, gone or moved.
    told: Vec<(u64, Pose2)>,
}

impl Default for Line {
    fn default() -> Self {
        Self::new(MapperConfig::default())
    }
}

fn pose(p: Pose2) -> Value {
    json!([p.x, p.y, p.yaw])
}

impl Line {
    pub fn new(cfg: MapperConfig) -> Self {
        Self {
            cfg,
            mapper: None,
            first: None,
            events: Vec::new(),
            t_ns: 0,
            told: Vec::new(),
        }
    }

    /// One message in; the reply, if the line has one, out. An `Err` is one plain sentence, and the program ends on it.
    pub fn handle(&mut self, text: &str) -> Result<Option<String>, String> {
        let m: In = serde_json::from_str(text).map_err(|e| format!("not a message of the line: {e}"))?;
        let said = match m {
            In::Start(s) => {
                self.start(s)?;
                None
            }
            In::Moved(s) => {
                let first = *self.first.get_or_insert(s.pose());
                let mapper = self.mapper.as_mut().ok_or("a movement came before the start")?;
                let p = first.between(s.pose());
                self.t_ns = s.t_ns;
                mapper.on_move(Sample { t_ns: s.t_ns, x: p.x, y: p.y, yaw: p.yaw });
                self.collect();
                None
            }
            In::View(v) => Some(self.view(v)?),
            In::Ask { what } => Some(match what.as_str() {
                "map" => self.map()?,
                "home" => self.home()?,
                other => return Err(format!("ask.what is map or home, not {other:?}")),
            }),
        };
        Ok(said.map(|v| v.to_string()))
    }

    fn start(&mut self, s: Start) -> Result<(), String> {
        if s.version != VERSION {
            return Err(format!("the line is version {VERSION}, the message is of {}", s.version));
        }
        let mut cfg = self.cfg.clone();
        cfg.odometry.along_per_m = s.along_per_m;
        cfg.odometry.across_per_m = s.along_per_m;
        cfg.odometry.yaw_per_rad = s.turn_per_rad;
        cfg.odometry.yaw_per_m = s.turn_per_m;
        cfg.odometry.yaw_per_s = s.turn_per_s;
        self.mapper = Some(match s.home {
            None => Mapper::new(cfg),
            Some(h) => {
                if h.get("mapper").and_then(Value::as_str) != Some(NAME) {
                    return Err("the saved home is not one of maploc's".into());
                }
                let own = h.get("own").cloned().unwrap_or(Value::Null);
                let session: Session = serde_json::from_value(own)
                    .map_err(|e| format!("the saved home cannot be read: {e}"))?;
                if session.version != SESSION_VERSION {
                    return Err(format!(
                        "the saved home is of session version {}, this is {SESSION_VERSION}",
                        session.version
                    ));
                }
                Mapper::resume(cfg, session)
            }
        });
        self.first = None;
        self.told.clear();
        Ok(())
    }

    /// The map's keyframes, each by the time it began, when they are not the ones told last. A solve of the newest few
    /// moves them without a new map number, so their places themselves are compared.
    fn stands(&mut self) -> Option<Value> {
        let now: Vec<(u64, Pose2)> = self.mapper.as_ref()?.map_keyframes().map(|(p, k)| (k.t_start_ns, p)).collect();
        let same = now.len() == self.told.len()
            && now.iter().zip(&self.told).all(|(a, b)| {
                a.0 == b.0 && a.1.dist(b.1) < STAND_M && wrap(a.1.yaw - b.1.yaw).abs() < STAND_RAD
            });
        if same {
            return None;
        }
        let said = now.iter().map(|(t, p)| json!([t, p.x, p.y, p.yaw])).collect();
        self.told = now;
        Some(said)
    }

    fn collect(&mut self) {
        let Some(m) = self.mapper.as_mut() else { return };
        for e in m.take_events() {
            match e {
                Event::LoopClosed { to, .. } => {
                    let at = m.graph().nodes[to];
                    self.events.push(json!({"what": "recognised", "at": pose(at)}));
                }
                Event::PutRight { most_m, map } => {
                    self.events.push(json!({"what": "put_right", "most_m": most_m, "map": map}));
                }
                Event::Lost { cause } => {
                    self.events.push(json!({"what": "lost", "why": format!("{cause:?}").to_lowercase()}));
                }
                Event::Relocalized { pose: p, .. } => {
                    self.events.push(json!({"what": "found", "at": pose(p)}));
                }
                Event::MapRestarted { .. } => {
                    self.events.push(json!({"what": "restarted", "map": m.map_version()}));
                }
                _ => {}
            }
        }
    }

    fn view(&mut self, v: View) -> Result<Value, String> {
        let m = self.mapper.as_mut().ok_or("a view came before the start")?;
        if self.first.is_none() {
            return Err("a view came before any movement".into());
        }
        let t_ns = v.t_ns;
        self.t_ns = self.t_ns.max(t_ns);
        m.on_view(v);
        let p = m.pose_at(t_ns).ok_or("a view came before any movement")?;
        let spread = m.spread();
        let sigma = spread[0][0].max(spread[1][1]).sqrt();
        let state = if m.lost().is_some() {
            "lost"
        } else if sigma > m.config().unsure_sigma_m || spread[2][2].sqrt() > m.config().unsure_sigma_rad {
            "unsure"
        } else {
            "ok"
        };
        let map = m.map_version();
        self.collect();
        let stands = self.stands();
        Ok(json!({
            "is": "answer", "stands": stands, "t_ns": t_ns, "pose": pose(p), "spread": spread, "state": state,
            "map": map, "events": std::mem::take(&mut self.events),
        }))
    }

    fn map(&mut self) -> Result<Value, String> {
        let m = self.mapper.as_ref().ok_or("an ask came before the start")?;
        let res = m.config().keyframe.res_m;
        let version = m.map_version();
        Ok(match m.grid(res) {
            None => json!({"is": "map", "t_ns": self.t_ns, "map": version, "res_m": res, "origin": [0.0, 0.0],
                           "width": 0, "height": 0, "cells": ""}),
            Some(g) => {
                let cells: String = g
                    .cells
                    .iter()
                    .map(|c| match c {
                        Cell::Occupied => '#',
                        Cell::Free => '.',
                        Cell::Unknown => '?',
                    })
                    .collect();
                json!({"is": "map", "t_ns": self.t_ns, "map": version, "res_m": g.res, "origin": g.origin,
                       "width": g.w, "height": g.h, "cells": cells})
            }
        })
    }

    /// What to keep: one view for each kept keyframe, in the line's own form (the robot's frame taken as the map's, the
    /// origin where the keyframe stood), and the session in `own`.
    fn home(&mut self) -> Result<Value, String> {
        let m = self.mapper.as_mut().ok_or("an ask came before the start")?;
        // A keyframe still open belongs to the home.
        m.flush();
        self.collect();
        let m = self.mapper.as_ref().ok_or("an ask came before the start")?;
        let views: Vec<Value> = m
            .map_keyframes()
            .filter(|(_, k)| !k.occ.is_empty())
            .map(|(p, k)| {
                let at = |c: [f64; 2]| {
                    let q = p.apply(c);
                    json!([q[0], q[1], 0.0])
                };
                json!({
                    "is": "view", "t_ns": k.t_start_ns, "sensor": "kept", "origin": [p.x, p.y, 0.0],
                    "sigma_m": k.res_m / 2.0,
                    "points": k.occ_points().map(at).collect::<Vec<_>>(),
                    "free": k.free_points().map(at).collect::<Vec<_>>(),
                })
            })
            .collect();
        let own = serde_json::to_value(m.session()).map_err(|e| format!("the home cannot be written: {e}"))?;
        Ok(json!({"is": "home", "mapper": NAME, "mapper_version": env!("CARGO_PKG_VERSION"), "views": views, "own": own}))
    }
}
