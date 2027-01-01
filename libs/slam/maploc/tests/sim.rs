// From Pollen's microduck maploc at 094d4bb4, Apache-2.0, changed by us.
//! The mapper against a synthetic world with ground truth: does it actually know where it is?

use maploc::grid::Cell;
use maploc::mapper::{Event, KeyframePolicy, Mapper, MapperConfig, Session};
use maploc::se2::{Pose2, wrap};
use maploc::sim::{Drift, Out, Prism, Robot, Step, World};

fn living_room() -> World {
    World::room(4.0, 3.0)
        .with_table(2.4, 1.8, 3.4, 2.6)
        .with(Prism::rect(0.0, 1.2, 0.5, 1.9, 0.0, 0.45)) // a sofa end against the wall
        .with(Prism::rect(1.6, 0.0, 2.3, 0.35, 0.0, 0.5)) // a low cabinet
        .with(Prism::rect(1.9, 1.3, 2.1, 1.5, 0.0, 0.15)) // a low box in the middle
}

fn realistic_drift() -> Drift {
    Drift {
        scale: 0.03,
        slip_per_m: 0.02,
        yaw_bias: 0.5f64.to_radians() / 10.0,
        yaw_scale: 0.015,
    }
}

/// A mapper told what a robot of these faults would tell it: the odometry's doubt per metre and per radian.
fn config() -> MapperConfig {
    let mut c = MapperConfig::default();
    c.odometry.along_per_m = 0.04;
    c.odometry.across_per_m = 0.04;
    c.odometry.yaw_per_rad = 0.03;
    c.odometry.yaw_per_m = 0.01;
    c.odometry.yaw_per_s = realistic_drift().yaw_bias;
    c
}

/// A lap of the room, a turn on the spot at every second corner.
fn lap() -> Vec<Step> {
    let pts = [
        [1.0, 0.8],
        [2.2, 0.8],
        [3.3, 0.9],
        [3.3, 1.5],
        [2.8, 1.5],
        [2.2, 1.1],
        [1.5, 1.4],
        [1.0, 2.0],
        [1.0, 2.6],
        [1.6, 2.5],
        [2.0, 2.0],
        [1.4, 1.2],
        [1.0, 0.8],
    ];
    let mut v = Vec::new();
    for (i, p) in pts.into_iter().enumerate() {
        v.push(Step::Walk { to: p });
        if i % 2 == 0 && i + 1 < 13 {
            v.push(Step::Turn { yaw: 0.0 });
            v.push(Step::Turn { yaw: 3.0 });
            v.push(Step::Turn { yaw: -3.0 });
        }
    }
    v
}

struct Run {
    mapper: Mapper,
    robot: Robot,
    /// Where the robot began, in the world: the map's frame is the odometry frame, which begins there.
    from: Pose2,
    events: Vec<Event>,
}

fn run(mapper: Mapper, robot: Robot, steps: &[Step]) -> Run {
    let from = robot.truth;
    let mut r = Run { mapper, robot, from, events: Vec::new() };
    drive(&mut r, steps);
    r
}

fn drive(r: &mut Run, steps: &[Step]) {
    let Run { mapper, robot, events, .. } = r;
    robot.run(steps, &mut |o| {
        match o {
            Out::Move(s) => mapper.on_move(s),
            Out::View(v) => mapper.on_view(v),
        }
        events.extend(mapper.take_events());
    });
}

/// The truth in the map's frame.
fn truth_in_map(r: &Run) -> Pose2 {
    r.from.between(r.robot.truth)
}

fn err(a: Pose2, b: Pose2) -> (f64, f64) {
    (a.dist(b), wrap(a.yaw - b.yaw).abs().to_degrees())
}

fn start() -> Robot {
    Robot::new(living_room(), Pose2::new(1.0, 0.8, 0.0), realistic_drift())
}

fn count(events: &[Event], f: impl Fn(&Event) -> bool) -> usize {
    events.iter().filter(|e| f(e)).count()
}

/// The largest heading error at the end of each step of two laps, degrees, for a robot that counts its turns 1 % wrong and does not know it.
fn worst_heading(walls: bool) -> f64 {
    let mut cfg = config();
    cfg.odometry.yaw_per_rad = 0.01;
    cfg.odometry.yaw_per_m = 0.0;
    cfg.odometry.yaw_per_s = 0.0;
    if !walls {
        cfg.walls.least_m = f64::INFINITY;
    }
    let mut robot = start();
    robot.drift = Drift { yaw_scale: 0.01, ..Drift::NONE };
    let mut r = run(Mapper::new(cfg), robot, &[]);
    let mut worst = 0.0f64;
    let mut steps = lap();
    steps.extend(lap());
    for s in steps {
        drive(&mut r, &[s]);
        let (_, a) = err(r.mapper.pose().expect("it has a place"), truth_in_map(&r));
        worst = worst.max(a.abs());
    }
    worst
}

#[test]
fn walls_hold_the_heading_of_a_robot_that_counts_its_turns_wrong() {
    let (with, without) = (worst_heading(true), worst_heading(false));
    eprintln!("largest heading error {with:.2}°, without the walls {without:.2}°");
    assert!(with < 0.6 * without, "{with:.2} against {without:.2}");
}

#[test]
fn tracking_beats_odometry_over_two_laps() {
    let mut steps = lap();
    steps.extend(lap());
    let r = run(Mapper::new(config()), start(), &steps);
    let truth = truth_in_map(&r);
    let pose = r.mapper.pose().expect("tracking at the end");
    let (e_map, a_map) = err(pose, truth);
    let (e_odo, a_odo) = err(r.robot.odom, truth);
    eprintln!("mapper error {e_map:.3} m {a_map:.1}°, odometry error {e_odo:.3} m {a_odo:.1}°");
    assert!(r.mapper.lost().is_none());
    assert!(e_map < 0.10, "mapper ended {e_map:.3} m off");
    assert!(e_map < 0.5 * e_odo, "no better than odometry: {e_map:.3} vs {e_odo:.3}");
}

#[test]
fn a_robot_that_stands_and_turns_still_gets_places() {
    // The stop policy: keyframes open only while the robot stands. A look round at each corner is what it gets places from.
    let mut steps = Vec::new();
    for p in [[1.0, 0.8], [2.0, 0.8], [3.0, 1.0], [3.0, 2.0], [2.0, 2.2], [1.0, 2.0], [1.0, 0.8]] {
        steps.push(Step::Walk { to: p });
        steps.push(Step::Stop { secs: 3.0 });
        for yaw in [1.5, 3.0, -1.5, 0.0] {
            steps.push(Step::Turn { yaw });
            steps.push(Step::Stop { secs: 3.0 });
        }
    }
    let mut c = config();
    c.policy = KeyframePolicy::Stops;
    let r = run(Mapper::new(c), start(), &steps);
    for e in &r.events {
        eprintln!("{}", format!("{e:?}").chars().take(200).collect::<String>());
    }
    let kfs = count(&r.events, |e| matches!(e, Event::Keyframe { .. } | Event::Covered { .. }));
    let (e, _) = err(r.mapper.pose().expect("tracking at the end"), truth_in_map(&r));
    let (e_odo, _) = err(r.robot.odom, truth_in_map(&r));
    eprintln!("{kfs} places, error {e:.3} m, odometry {e_odo:.3} m");
    assert!(kfs >= 20, "{kfs} places");
    assert!(e < e_odo, "no better than odometry: {e:.3} vs {e_odo:.3}");
    let g = r.mapper.grid(0.05).unwrap();
    assert!(g.count(Cell::Occupied) > 100);
}

fn mapped_room() -> Run {
    let mut steps = lap();
    steps.extend(lap());
    run(Mapper::new(config()), start(), &steps)
}

#[test]
fn a_low_box_is_on_the_map_and_a_table_top_is_not() {
    let r = mapped_room();
    let g = r.mapper.grid(0.05).unwrap();
    let at = |x: f64, y: f64| {
        let p = r.from.between(Pose2::new(x, y, 0.0));
        let i = ((p.x - g.origin[0]) / g.res) as usize;
        let j = ((p.y - g.origin[1]) / g.res) as usize;
        g.cells[j * g.w + i]
    };
    let occupied_near = |x0: f64, y0: f64, x1: f64, y1: f64| {
        let mut n = 0;
        let mut x = x0;
        while x <= x1 {
            let mut y = y0;
            while y <= y1 {
                n += usize::from(at(x, y) == Cell::Occupied);
                y += 0.05;
            }
            x += 0.05;
        }
        n
    };
    // The 15 cm box at (1.9-2.1, 1.3-1.5), with 10 cm of slack for the map's own error.
    let box_cells = occupied_near(1.8, 1.2, 2.2, 1.6);
    // Under the table top (2.4-3.4, 1.8-2.6), away from its legs: nothing a low robot hits.
    let under_table = occupied_near(2.6, 2.0, 3.2, 2.4);
    eprintln!("box cells {box_cells}, under the table {under_table}");
    assert!(box_cells >= 2, "the low box was erased");
    assert_eq!(under_table, 0, "the table top was drawn as a wall");
}

#[test]
fn lapping_one_room_the_map_stops_growing() {
    // Eight laps of the same room: the later ones are keyframes at places the map already has twice. They must not each become
    // a keyframe, and the robot must still know where it is.
    let mut steps = Vec::new();
    for _ in 0..8 {
        steps.extend(lap());
    }
    let r = run(Mapper::new(config()), start(), &steps);
    let kfs = count(&r.events, |e| matches!(e, Event::Keyframe { .. }));
    let covered = count(&r.events, |e| matches!(e, Event::Covered { .. }));
    let (e, a) = err(r.mapper.pose().expect("tracking at the end"), truth_in_map(&r));
    let (e_odo, _) = err(r.robot.odom, truth_in_map(&r));
    eprintln!("{} keyframes: {kfs} kept, {covered} covered; error {e:.3} m {a:.1}°, odometry {e_odo:.3} m", kfs + covered);
    assert!(covered * 3 > kfs + covered, "only {covered} of {} covered", kfs + covered);
    assert!(e < 0.5 * e_odo, "no better than odometry: {e:.3} vs {e_odo:.3}");
}

/// How close a relocalization must land to the truth; the map's own error, not the search's.
const RELOC_M: f64 = 0.15;
const RELOC_DEG: f64 = 6.0;

fn relocalized_after(events: &[Event]) -> Option<usize> {
    events.iter().find_map(|e| match e {
        Event::Relocalized { after_keyframes, .. } => Some(*after_keyframes),
        _ => None,
    })
}

/// A short wander of a few keyframes from wherever the robot is.
fn wander(from: [f64; 2]) -> Vec<Step> {
    let mut v = Vec::new();
    for _ in 0..2 {
        for d in [[0.4, 0.0], [0.4, 0.4], [0.0, 0.4], [0.0, 0.0]] {
            v.push(Step::Walk { to: [from[0] + d[0], from[1] + d[1]] });
            v.push(Step::Turn { yaw: 1.5 });
            v.push(Step::Turn { yaw: -1.5 });
        }
    }
    v
}

fn reboot(r: &Run, truth: Pose2) -> Run {
    let session: Session = serde_json::from_str(&serde_json::to_string(&r.mapper.session()).unwrap()).unwrap();
    let mapper = Mapper::resume(config(), session);
    // A fresh odometry frame: wherever it boots is the origin. The truth is compared in the saved map's frame.
    let mut run = Run { mapper, robot: Robot::new(living_room(), truth, realistic_drift()), from: r.from, events: Vec::new() };
    run.from = r.from;
    run
}

fn relocated_error(r2: &Run, parked_from: Pose2) -> (f64, f64) {
    // The new odometry frame begins where the robot booted; the relocalised pose is in the saved map's frame.
    let truth = parked_from.between(r2.robot.truth);
    err(r2.mapper.pose().expect("not tracking"), truth)
}

#[test]
fn after_a_power_cycle_in_place_it_resumes_where_it_was() {
    let r = mapped_room();
    let parked = r.robot.truth;
    let mut r2 = reboot(&r, parked);
    assert!(r2.mapper.lost().is_some(), "a rebooted mapper cannot know where it is yet");
    let steps = wander([parked.x, parked.y]);
    drive(&mut r2, &steps);
    for e in &r2.events {
        if let Event::Searched { .. } = e {
            eprintln!("{e:?}");
        }
    }
    let n = relocalized_after(&r2.events).expect("never relocalized after reboot");
    let (e, a) = relocated_error(&r2, r.from);
    eprintln!("relocalized after {n} keyframes, error {e:.3} m {a:.1}°");
    assert!(e < RELOC_M && a < RELOC_DEG, "{e:.3} m {a:.1}°");
}

#[test]
fn after_a_power_cycle_somewhere_else_it_searches_the_whole_map() {
    let r = mapped_room();
    let moved = Pose2::new(2.8, 1.2, -2.5);
    let mut r2 = reboot(&r, moved);
    drive(&mut r2, &wander([moved.x, moved.y]));
    let n = relocalized_after(&r2.events).expect("never relocalized after being moved while off");
    let (e, a) = relocated_error(&r2, r.from);
    eprintln!("relocalized after {n} keyframes, error {e:.3} m {a:.1}°");
    assert!(e < RELOC_M && a < RELOC_DEG, "{e:.3} m {a:.1}°");
}

/// The mapped room, then the robot is carried 1.6 m away with its wheels still, and wanders there.
fn carried(cfg: MapperConfig) -> Run {
    let mut steps = lap();
    steps.extend(lap());
    let mut r = run(Mapper::new(cfg), start(), &steps);
    let to = Pose2::new(2.6, 1.0, 2.2);
    drive(&mut r, &[Step::Carry { to }]);
    drive(&mut r, &wander([to.x, to.y]));
    r
}

/// The widest place a search looked in while the robot was lost, and whether it joined the map.
fn widest_search(r: &Run) -> f64 {
    r.events
        .iter()
        .filter_map(|e| match e {
            Event::Searched { scope: "nearby", half_xy, .. } => Some(*half_xy),
            _ => None,
        })
        .fold(0.0, f64::max)
}

#[test]
fn a_robot_that_lost_itself_is_looked_for_only_where_its_wheels_can_have_taken_it() {
    // Carried 1.6 m away with its wheels still: the views say it is somewhere else, the wheels say it has not moved. A robot
    // lost for a moment can only have gone as far as the wheels let it since it was last sure, so the search must stay within
    // that, and two agreeing narrow views of a place metres away must not take it there.
    let r = carried(config());
    let lost = count(&r.events, |e| matches!(e, Event::Lost { .. }));
    let reach = widest_search(&r);
    eprintln!("lost {lost} times, widest search {reach:.2} m, relocalized: {:?}", relocalized_after(&r.events));
    assert!(lost >= 1, "it never noticed the carry");
    assert!(reach < 1.0, "searched {reach:.2} m round the wheels' place");

    // The same scene with the reach opened to the whole room does search it all, and finds the true place: the test tells
    // the two rules apart.
    let mut wide = config();
    wide.lost_reach_min_m = 6.0;
    let w = carried(wide);
    let reach = widest_search(&w);
    eprintln!("with the reach opened wide: searched {reach:.1} m, relocalized: {:?}", relocalized_after(&w.events));
    assert!(reach > 5.0, "the scene cannot show the fault");
}

#[test]
fn a_robot_lost_with_almost_nothing_mapped_begins_again_under_a_new_map_number() {
    // Carried away after its first places: too little is mapped to search, so the map is begun again. Who holds places of the
    // old map must be told, by the event and by the number.
    for few in 1..8 {
        let mut r = run(Mapper::new(config()), start(), &lap()[..few]);
        let to = Pose2::new(2.6, 1.0, 2.2);
        drive(&mut r, &[Step::Carry { to }]);
        drive(&mut r, &wander([to.x, to.y]));
        let again = count(&r.events, |e| matches!(e, Event::MapRestarted { .. }));
        if again > 0 {
            let right = count(&r.events, |e| matches!(e, Event::PutRight { .. }));
            assert_eq!(r.mapper.map_version() as usize, right + again, "{right} times put right, {again} times begun again");
            return;
        }
    }
    panic!("no scene in which it begins again");
}
