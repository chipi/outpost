"""outpost-runner referee: the runner in front of Mission Control's navigator API (RFC-0021 step 6, RFC-0022).

    outpost-runner referee --data <data> --out state/nav --host-service http://127.0.0.1:8050      # the sockets the host service gives for the robot

Mission Control talks to this as it talked to the navigator API (the same methods, on the same TCP address), and every
call passes through unchanged to the navigator API (the robot's registered NAVIGATOR_API: duck.nav.server for the
duck), which this starts as its own process with only the robot's sockets and the camera's: `robot` and `depth` always, `map` only
when the robot's profile names a map source (`localisation.source`; the duck's mapd. The NXT's connector has no map, RFC-0038 step 9b).
What the navigator does not get stays here:

- **The truth:** the host's body server, sampled while a goal runs (outpost_host.truth). A host with `truth_port: null` has none:
  there is no sampler, no camera server, no truth guardrails and no `truth_connections` check, and the official copy is made with
  no tick paired (a real robot's way through the runner).
- **The camera:** served on the host's camera socket (outpost_runner.camera), from the truth.
- **The truth guardrails** (`contact`, `fall`, `drop_clearance`, the robot inside a `no_go_area`): checked against the
  truth (outpost_runner.guard.TruthGuard); a broken one stops the run through the API's `goal.break`, and the run ends
  `stopped_by_guardrail` as one the navigator broke itself. Evaluated by the profile version read at each `goal.start`,
  the one the navigator reads; a navigator answering another one has its goal cancelled.
- **The free box:** a goal that would plan on the core's all-free box (no live map, no `map`, no `map_mode`) is refused `free_box_blind_hazard`
  on a host that simulates a scene with a drop or a box below the floor, when the navigator says in `hello` that its robot senses no drops
  (contract 1.11; scenemode.free_box_refusal).
- **The clock:** the simulator's time beside the wall clock's, in each truth sample (`truth.jsonl`) and as `clock {sim_s, wall_s,
  rtf}` in the run's `runner.json`. A real-time factor under `--rtf-low` (default outpost_host.truth.RTF_LOW) after a few seconds is the
  anomaly `rtf_low`, told to the navigator with `goal.anomaly` (contract 1.6), and the run has no verdict (Mission Control reads the
  anomaly). A host with no simulated time (the NXT's) has no clock and no check.
- **The official recording:** each goal run's run is the navigator's (written to `--out`/payload-data) copied into the
  Observatory's data folder with the truth put in (runfile.truthcopy), under the key `goal.start` answered with.

Two more methods, the runner's own: `runner.status` -> {navigator_pid, truth_connections {checks, max}, goals, last_goal, placement}:
how many TCP connections the navigator's process held to the truth's port, looked at every 2 s while a goal ran; and `runner.place
{start_pose?, scene?}`, which puts the robot at a start pose (NavRunner.place; ADR-0040 decision 3) by asking the host service for a restart of the
simulator, and answers at once with the `placement` that `runner.status` then keeps."""

from __future__ import annotations

import argparse
import hmac
import json
import math
import os
import signal
import socket
import socketserver
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path

import outpost_host
from outpost_host.service import is_loopback
from outpost_runner import goalcheck, hostsession, mapperproc, perceptioncheck, robots, scenemode
from outpost_runner.camera import CameraServer
from outpost_runner.remote import (REPO, add_impairment_arg, ended, evaluator_layout, evaluator_truth,
                                  impairment_in_force, models_options, navigator_env, perception_options, sensor_noise,
                                  truth_connections)
from outpost_runner.partrecord import PartRecording, PartRefused, rate_of
from outpost_runner.rpc import Rpc
from outpost_runner.guard import TRUTH, TruthGuard
from outpost_runner.placement import HostService, Refused as PlaceRefused
from runfile import build as runbuild
from runfile import gridfile, installation, jsonrpc, keys, lag, provenance, registry, scenefile, steppedclock
from runfile.catalog import default_data
from runfile.profile import load_profile
from runfile.profilestore import resolve
from runfile.navcontract import CALIBRATION_ENDS, ContractError, ENDS, check_hello, check_state, names_of, speaks
from runfile.truthcopy import TruthCopy, TruthLog
from outpost_host.truth import HZ, RTF_LOW, Sampler

def say(text: str) -> None:
    """One line of the referee's log, with the wall-clock time it was said at (the gate's and the sampler's lines carry theirs: a stall is found by comparing them)."""
    print(f"{lag.stamp()} outpost-runner referee: {text}", flush=True)


def no_truth(wall_ns, max_gap_ns):
    return None


def unchecked(has_truth: bool, guardrails: list) -> list:
    """The truth guardrails a goal asked for that no one checks (a host with no truth), each once, in the order asked."""
    return [] if has_truth else list(dict.fromkeys(g["name"] for g in guardrails if g["name"] in TRUTH))


STARTED_S = 60.0         # the navigator API answers within this, or the runner gives up
PLACE_STALL_S = outpost_host.RESTART_S + 60.0   # how long the host service may go without a step of its work: longer than one restart of the simulator, its longest step (the wait is per step, not for the whole)
TRUTH_S = 10.0           # the truth answers within this once the restart has settled
WATCH_S = 0.2            # how often a goal's run is copied and its state asked
WATCHER, STARTER = "referee-watch", "referee-start"      # the referee's members of a stepped run's clock
STEPPED_END_S = 10.0     # real seconds a reader of a stepped goal's end waits for the watch to finish it
ROUTE_EVERY = 40         # truth samples between two looks at the navigator's connections (2 s at 20 Hz)
READS = ("map", "state", "objects", "inventory", "site_pose")   # what the navigator sees: answered on a connection of their own


SHARED_SENSORS = Path(__file__).resolve().parents[4] / "sensors"      # the repository's sensor pages (RFC-0043 section 3.1)


def provenance_field(runner, evaluator) -> dict:
    """`{"provenance": block}` for the official run's record (RFC-0043 section 3.4, integration step e), or {} when no sensor of the evaluator's profile names a page. The referee writes it
    and the navigator is never told: the installation and the units file are not the navigator's (ADR-0022). Whatever goes wrong here is said in the block, never raised: a goal still starts."""
    try:
        try:
            inst = installation.load(required=False)
        except installation.InstallationError:
            inst = None            # an installation that does not parse is the host service's to refuse; here the units are simply not named
        block = provenance.for_robot(inst, runner.robot_name, evaluator, SHARED_SENSORS)
    except Exception as exc:       # noqa: BLE001 - the run starts whatever the pages and the units are
        return {"provenance": {"error": provenance.scrub(f"{type(exc).__name__}: {exc}")}}
    return {"provenance": block} if block else {}


def time_of(p: dict) -> float | None:
    """How long a goal may take, in seconds: the shortest of its budget's minutes, its `within_s` and its time_limit guardrails; None when it names none."""
    conditions = p.get("conditions") or {}
    named = [60.0 * m for m in [(p.get("budget") or {}).get("minutes")] if m]
    named += [s for s in [(conditions.get("done_when") or {}).get("within_s")] if s]
    named += [g["seconds"] for g in conditions.get("guardrails") or [] if g.get("name") == "time_limit" and g.get("seconds")]
    return float(min(named)) if named else None


def drawn(map_record: dict | None) -> bool:
    """Whether a goal runs on a map the robot draws itself (its `map` record says `live`)."""
    return bool(map_record) and map_record.get("mode") == scenemode.LIVE


class GoalWatch:
    """One goal run: its truth sampled, its truth guardrails checked, its run copied into the official one."""

    def __init__(self, runner: "NavRunner", key: str, guardrails: list, evaluator, navigator_profile: dict | None = None,
                 map_record: dict | None = None, part: PartRecording | None = None,
                 perception_part: PartRecording | None = None, perception: dict | None = None, stood: list | None = None,
                 perception_off: str | None = None, spec: dict | None = None, clock=time):
        """`evaluator`: the profile this goal is evaluated by (outpost_runner.robots.read_profile, read at its goal.start), recorded in the
        official run and runner.json beside what the navigator said it runs (`navigator_profile`). `map_record`: the map mode the runner
        handed the navigator (`scenemode.hand_over`), recorded as the official run's `map` and in runner.json; none for a goal that plans on
        what its robot senses (nothing is added then: such a run is as it was). `part`: the reader's recording the referee began for this goal (`PartRecording`, started before
        the navigator was asked); its file is merged into the official run, and it is stopped when the goal ends.
        `perception_part` and `perception`: the perception process's recording for this goal (RFC-0053 1.4, 3.3: a second controller, its file a second part) and its row (its pid,
        for the second count); `stood`: the truth the referee read of the robot standing, before the recording began and after (`NavRunner._stood`), the log's first samples, so a frame the process captured
        before the sampler's first sample is still placed; neither for a robot with no perception process (nothing is added then: such a run is as it was)."""
        self.runner, self.key, self.map_record = runner, key, map_record
        self.clock, self._began = clock, time.monotonic()       # a stepped run's clock (RFC-0062), or the standard module; the real time it took is in runner.json
        self.spec = spec or {}          # the goal as it was asked: what the check after it is about
        self.part, self.part_refused = part, None
        self.pcp, self.perception = perception_part, perception
        self.perception_off = {"state": "off", "reason": perception_off} if perception_off else None      # the row said so: the run's record and runner.json do too
        self.mapping_route = {"checks": 0, "max": None}          # the mapping process's own connections to the truth (RFC-0069, ADR-0022): expected 0; counted only for a goal on a map the robot draws itself
        self.perception_route = {"checks": 0, "max": None}       # the perception process's own connections to the truth (RFC-0053 3.3, the second count): expected 0
        self.evaluator, self.navigator_profile = evaluator.meta, navigator_profile
        self.evaluator_copy = getattr(evaluator, "copy", None)      # the profile itself, kept in the official run only (not runner.json)
        _, _, name = keys.split_key(key)
        self.dir = runner.out / name
        self.dir.mkdir(parents=True, exist_ok=True)
        # asked for and checked by no one: the goal runs, and says so (here, and in the run's evaluator_truth)
        self.not_enforced = unchecked(runner.has_truth, guardrails)
        self.evaluator_truth = evaluator_truth(runner.host, self.not_enforced)
        self.impairment = impairment_in_force(runner.variant, getattr(runner, "depth_impairment", None), evaluator)
        self.sensor_noise = sensor_noise(runner.variant, getattr(runner, "depth_impairment", None), evaluator)
        self.evaluator_data = getattr(evaluator, "data", None)
        self.build = runbuild.of(REPO, runner.host, runner.variant, self.impairment,
                                ctrl=runbuild.controller(evaluator),
                                sim_checkout=outpost_host.checkout(runner.host) if runner.variant == "sim" else None)
        if clock is not time:
            self.build = {**self.build, "clock": "stepped"}        # the run says it: no real-time factor and no delay of the machine is in it
        self.truth_log = TruthLog(self.dir / "truth.jsonl", behind=True) if runner.has_truth else None
        for each in (stood or ()) if self.truth_log else ():
            self.truth_log.add(*each)
        self.copy = TruthCopy(keys.run_dir(runner.payload_data, key), keys.run_dir(runner.data, key), key,
                              self.truth_log.nearest if self.truth_log else no_truth,
                              run={"evaluator_profile": self.evaluator, **({"evaluator_profile_copy": self.evaluator_copy} if self.evaluator_copy else {}),
                                   "evaluator_scene": runner.evaluator_scene,
                                   "evaluator_truth": self.evaluator_truth, "build": self.build, **({"map": map_record} if map_record else {}),
                                   "sensor_noise": self.sensor_noise,
                                   **({"perception": self.perception_off} if self.perception_off else {}),
                                   **provenance_field(runner, evaluator),
                                   **({"evaluator_layout": layout} if (layout := evaluator_layout(runner.scene.path, runner.data)) else {})})
        for each in (part, perception_part):
            if each is not None and each.path is not None:
                self.copy.add_part(each.path)           # before the first pump: the run record names it
        self.guard = TruthGuard(guardrails, profile=evaluator, scene=runner.scene) if runner.has_truth else None
        self.broken = None
        self.state = None
        self.rtf_low = None           # the clock when its factor first read below the threshold: the run has no verdict
        self._objects_v = -1          # the objects version last seen: asked again, the API leaves them out
        self.route = {"checks": 0, "max": None}
        self._lock = threading.Lock()          # the copy: the pump and the finish
        self._finish_lock = threading.Lock()   # one finish at a time: a second caller (the watch, a goal.status that saw the end, close) returns when the first is complete
        self._done = threading.Event()
        self.sampler = Sampler(runner.host, on_sample=self._sample, **({"clock": clock} if clock is not time else {})) if runner.has_truth else None

    def start(self) -> "GoalWatch":
        if self.sampler:
            self.sampler.start()
        if self.clock is not time:
            self._member = self.clock.expect(WATCHER, free=True)
        threading.Thread(target=self._watch if self.clock is time else self._stepped, name=f"goal-watch-{self.key}", daemon=True).start()
        return self

    def _sample(self, s) -> None:
        self.truth_log.add(s.wall_ns, s.pose, s.z, s.quat, s.sim_time)
        if self.sampler.samples % ROUTE_EVERY == 1:
            self._count_route()
        if self.broken is not None or self._done.is_set():
            return
        b = self.guard.check(s.pose, s.z)
        if b:
            self.broken = b
            try:
                self.runner.api("goal.break", {"name": b[0], "detail": b[1]})
            except Exception as e:      # noqa: BLE001 - said where the operator reads the runner, and the next sample tries again
                say(f"goal.break {b[0]} failed: {type(e).__name__}: {e}")
                self.broken = None

    def _count_route(self) -> None:
        """The navigator's connections to the truth, counted (ADR-0022). With --no-truth the truth is not read, but the address the host had is still known, and a
        navigator that reaches it is still seen."""
        address = outpost_host.truth_address(self.runner.host) or getattr(self.runner, "truth_known", None)
        routes = [a for a in (address, ("127.0.0.1", self.runner.listen_port) if self.runner.listen_port else None) if a]     # `runner.truth` is open on loopback: the referee's own port too
        routes += getattr(self.runner, "reader_routes", ())         # a reader's stream, control seam and recordings: the navigator reaches a sensor through its camera socket only
        routes += hostsession.perception_routes(self.perception)    # the perception process's control seam: the navigator is handed none of it (RFC-0053 3.3)
        counts = [n for n in (truth_connections(self.runner.proc.pid, a) for a in routes) if n is not None]
        n = sum(counts) if counts else None
        if n is not None:
            self.route["checks"] += 1
            self.route["max"] = max(self.route["max"] or 0, n)
        self._count_perception(address)
        self._count_mapping(address)

    def _count_mapping(self, truth_address) -> None:
        """The mapping process's own connections to the truth's address and the referee's port, as `_count_perception` counts the perception process's: a mapper that held one would defeat ADR-0022, and
        the navigator's count does not see it. Nothing for a goal on a known map."""
        pid = getattr(getattr(self.runner, "mapper", None), "pid", None)
        if not drawn(self.map_record) or not isinstance(pid, int):
            return
        routes = [a for a in (truth_address, ("127.0.0.1", self.runner.listen_port) if self.runner.listen_port else None) if a]
        counts = [n for n in (truth_connections(pid, a) for a in routes) if n is not None]
        if counts:
            self.mapping_route["checks"] += 1
            self.mapping_route["max"] = max(self.mapping_route["max"] or 0, sum(counts))

    def _count_perception(self, truth_address) -> None:
        """The second count (RFC-0053 3.3): the perception PROCESS's own connections to the truth's address and the referee's port. A model process that held one would defeat the sibling
        design, and the navigator's count does not see it. Nothing for a goal with no perception process."""
        pid = (self.perception or {}).get("pid")
        if not isinstance(pid, int) or isinstance(pid, bool):
            return
        routes = [a for a in (truth_address, ("127.0.0.1", self.runner.listen_port) if self.runner.listen_port else None) if a]
        counts = [n for n in (truth_connections(pid, a) for a in routes) if n is not None]
        if counts:
            self.perception_route["checks"] += 1
            self.perception_route["max"] = max(self.perception_route["max"] or 0, sum(counts))

    def _stepped(self) -> None:
        """A stepped run's sampler and watch are one member of its clock, in one order, and the clock goes on for as long as it is there: from the goal's start to its end."""
        clock = self.clock
        clock.join(self._member, drives=True)
        try:
            each, n = max(1, round(WATCH_S * HZ)), 0
            while not self._done.is_set():
                clock.sleep(1.0 / HZ)
                n += 1
                if self.sampler is not None and self.sampler.error is None:
                    try:
                        self.sampler.sample()
                    except Exception as e:      # noqa: BLE001 - said once, and the sampler stops, as its own thread does
                        self.sampler.error = f"{type(e).__name__}: {e}"
                if n % each == 0:
                    self._look(n // each)
        except Exception as e:                  # noqa: BLE001 - the clock is gone with the simulator's program: the run ends here with what was copied
            say(f"{self.key}: the stepped clock: {type(e).__name__}: {e}")
            self.state = self.state or "failed"
            self.finish()
        finally:
            try:
                clock.leave()
            except Exception:                   # noqa: BLE001 - gone, as above
                pass

    def _watch(self) -> None:
        ticks = 0
        while not self._done.wait(WATCH_S):
            ticks += 1
            self._look(ticks)

    def _look(self, ticks: int) -> None:
        if self.sampler is None and ticks % (ROUTE_EVERY // 2) == 1:
            self._count_route()         # no sampler to count on (no truth read): the watch does
        self.pump()
        self.check_clock()
        try:
            st = self.runner.api("goal.status", {"decisions_since": 10 ** 9, "objects_since": self._objects_v})
            self._objects_v = st.get("objects_v", -1)
            state = check_state(st.get("state"))
        except ContractError as e:  # a state the contract does not have: the navigator's failure, said
            say(f"{self.key}: {e}")
            state = "failed"
        except Exception:           # noqa: BLE001 - the navigator API gone: the run ends here with what was copied
            state = "failed"
        if state in ENDS or state == "idle":
            self.state = state
            self.finish()

    def check_clock(self) -> None:
        """The real-time factor against the threshold: the first time it is under, the navigator is told (once, kept in its run)."""
        if self.sampler is None or self.rtf_low is not None or self._done.is_set():
            return
        low = self.sampler.rtf_low(self.runner.rtf_low)
        if low is None:
            return
        self.rtf_low = low
        if not speaks(self.runner.hello, "1.6"):
            return          # a 1.5 navigator cannot record it: runner.json still says so
        try:
            self.runner.api("goal.anomaly", {"kind": "rtf_low", "values": {**low, "below": self.runner.rtf_low},
                            "summary": f"the simulator ran at {low['rtf']:.2f} of real time ({low['sim_s']:.1f} s of simulated time in "
                                       f"{low['wall_s']:.1f} s), under {self.runner.rtf_low}: the run has no verdict"})
        except Exception as e:      # noqa: BLE001 - said, and the run goes on; runner.json carries it
            say(f"goal.anomaly rtf_low failed: {type(e).__name__}: {e}")

    def pump(self) -> None:
        with self._lock:
            if self.part_refused is not None:
                return                  # the copy stopped at the refusal with records read and dropped: it is not pumped again, the run is not compacted
            try:
                self.copy.pump()
            except FileNotFoundError:
                pass                    # the navigator has not opened its run yet
            except ValueError as exc:
                if not any(p is not None and p.path is not None and str(p.path) in str(exc) for p in (self.part, self.pcp)):
                    raise
                self._refuse_part(exc)

    def _refuse_part(self, exc: ValueError) -> None:
        """The merge refused the reader's recording (a topic outside the sensor rule, a snapshot, no metadata: never skipped, ADR-0022): said once, and the goal is cancelled, since a run
        that is meant to carry the recording cannot. `runner.json` keeps the sentence."""
        if self.part_refused is not None:
            return
        self.part_refused = str(exc)
        say(f"{self.key}: the reader's recording is refused, so the goal is cancelled: {exc}")
        try:
            self.runner.api("goal.cancel")
        except Exception as e:      # noqa: BLE001 - the navigator API gone: the gate stops the robot
            say(f"goal.cancel failed: {type(e).__name__}: {e}")

    def finish(self) -> None:
        with self._finish_lock:
            if self._done.is_set():
                return
            self.check_clock()
            self._done.set()
            if self.sampler:
                self.sampler.stop()
            stop_error = self.part.stop() if self.part is not None else None      # before the copy's last pump: the file is whole when it is read
            if stop_error:
                say(f"{self.key}: the reader's recording did not stop cleanly: {stop_error}")
            self.part_stop_error = stop_error
            pcp_error = self.pcp.stop() if self.pcp is not None else None         # the perception process writes its last answers here, a call in flight as `goal_ended` (Q27)
            if pcp_error:
                say(f"{self.key}: the perception process's recording did not stop cleanly: {pcp_error}")
            self.pcp_stop_error = pcp_error
            with self._lock:
                if self.truth_log:
                    self.copy.truth_ended(self.truth_log.last_ns)
                try:
                    # the navigator's own run ends `ended` whatever its goal came to; the runner saw the goal's state, so the official run's end says it
                    until = self.clock.time_ns() if any(p is not None and p.path is not None for p in (self.part, self.pcp)) else None     # the recording's stop: the part's last window runs to here (Q29)
                    more = {"part_until_ns": until} if until is not None else {}        # a goal with no reader finishes its copy as it always did
                    if self.pcp is not None and perceptioncheck.remote_of(self.pcp.path) == "live":
                        self.build = {**self.build, "remote": "live"}     # written only when a call reached a model (ADR-0028's amendment, rule 2); the run record has it from here, and runner.json
                        more["amend_run"] = {"build": self.build}
                    if drawn(self.map_record):       # what the run says of its map is told again with the count, now that it is known
                        more["amend_run"] = {**more.get("amend_run", {}), "map": {**self.map_record, "mapping_connections": dict(self.mapping_route)}}
                    if self.state in ENDS:
                        self.copy.finish(self.state, **more)
                    else:
                        self.copy.finish(**more)
                except (FileNotFoundError, ValueError) as e:
                    say(f"the run {self.key} could not be copied: {e}")
            if self.truth_log:
                self.truth_log.close()
            summary = self.summary()
            if self.pcp is not None:        # after the run is copied: the check reads the recording and the truth log, and changes nothing of the run (Q43)
                summary["perception_check"] = self.perception_check()
            judged = self.goal_check()
            if judged is not None:
                summary["goal_check"] = judged
            (self.dir / "runner.json").write_text(json.dumps(summary, indent=1))
            self.beside_the_run(json.dumps(summary, indent=1))
            say(f"{self.key} {self.state}: {json.dumps(summary)}")

    def beside_the_run(self, text: str) -> None:
        """The summary in the run's own folder of the data folder too, whole or not at all: the Observatory reads only that folder, and an archive moves it whole. Written once the goal is over,
        so nothing of it can reach the goal it is about; a run that was not copied has no folder to put it in."""
        folder = keys.run_dir(self.runner.data, self.key)
        if not (folder / "run.mcap").is_file():
            return
        try:
            tmp = folder / "runner.json.tmp"
            tmp.write_text(text)
            os.replace(tmp, folder / "runner.json")
        except OSError as e:
            say(f"{self.key}: runner.json could not be written beside the run: {e}")

    def saw_end(self, state: str) -> None:
        """A reader (Mission Control, through the referee) was told the goal ended in `state`: the goal's watch finds the end by polling, so it is finished here, before
        the reader's answer goes out. What the reader saw is then what the host service reads (`last_goal.state`), never `running` after it (a `down` or a `place`
        that follows at once was refused `goal_running` while the run was over: stage 5 of test-core-path, once)."""
        if self.clock is not time and self._done.wait(STEPPED_END_S):
            return                      # a stepped run is ended by its own watch, at the same moment of its clock whoever asks
        if not self._done.is_set():
            self.state = state
        self.finish()

    def summary(self) -> dict:
        return {"key": self.key, "state": self.state, "broken": self.broken, "truth_checked": self.guard.checked if self.guard else [], "not_enforced": self.not_enforced,
                "clock": self.sampler.clock() if self.sampler else None, "sampler": self.sampler.timing() if self.sampler else None,
                **({"real_s": round(time.monotonic() - self._began, 3)} if self.clock is not time else {}),
                "no_verdict": f"rtf_low: {self.rtf_low['rtf']} under {self.runner.rtf_low}" if self.rtf_low else
                f"truth_lost: {self.sampler.error}" if self.sampler and self.sampler.error else None,      # the sampler does not try again: what broke a rule in between was not seen
                "truth_samples": self.sampler.samples if self.sampler else 0, "truth_error": self.sampler.error if self.sampler else None, "truth_copy": self.copy.stats(),
                "truth_connections": dict(self.route), "evaluator_profile": self.evaluator, "navigator_profile": self.navigator_profile,
                "evaluator_scene": self.runner.evaluator_scene, "evaluator_truth": self.evaluator_truth, "build": self.build,
                "sensor_noise": self.sensor_noise, **({"map": self.map_record} if self.map_record else {}),
                **({"mapping_connections": dict(self.mapping_route)} if drawn(self.map_record) else {}), **self.part_summary()}

    def perception_check(self) -> dict:
        try:
            return perceptioncheck.check(self.pcp.path, self.truth_log, (self.runner.scene.raw or {}).get("objects"), self.evaluator_data, self.impairment)
        except Exception as exc:        # noqa: BLE001 - a check that fails is said in runner.json; the run, its verdict and its record are as they were
            return {"state": "error", "why": f"{type(exc).__name__}: {exc}"}

    def goal_check(self) -> dict | None:
        """RFC-0058 section 9, for a goal that found its object through perception; None for every other."""
        if not hostsession.needs_perception(self.spec):
            return None
        try:
            try:
                result = self.runner.api("goal.status", {"decisions_since": 10 ** 9}).get("result")
            except Exception as exc:    # noqa: BLE001 - a navigator that is gone gave no result: where the robot stands is still measured
                say(f"{self.key}: the goal's result could not be read for its check: {type(exc).__name__}: {exc}")
                result = None
            return goalcheck.check(self.spec, self.state, result, self.truth_log, (self.runner.scene.raw or {}).get("objects"), self.evaluator_data)
        except Exception as exc:        # noqa: BLE001 - as `perception_check`
            return {"state": "error", "why": f"{type(exc).__name__}: {exc}"}

    def part_summary(self) -> dict:
        """`part` (and `part_refused`) only for a goal the referee began a reader's recording for, so a robot with no reader has the summary it had."""
        if self.part is None:
            return self.perception_summary()
        out = {**self.perception_summary(), "part": {"recording": self.part.path.name} if self.part.path else {"none": self.part.none}}
        if self.part.capped:
            out["part"]["capped_at_s"] = self.part.cap_s          # the reader's cap (Q3): the goal's records after it are not in the run
        if getattr(self, "part_stop_error", None):
            out["part"]["stop_error"] = self.part_stop_error
        if self.part_refused:
            out["part_refused"] = self.part_refused
        return out

    def perception_summary(self) -> dict:
        """The perception process's recording and its second count (RFC-0053 3.3), only for a goal the referee began one for."""
        if self.pcp is None:
            return {"perception": dict(self.perception_off)} if self.perception_off else {}
        part = {"recording": self.pcp.path.name} if self.pcp.path else {"none": self.pcp.none}
        if self.pcp.capped:
            part["capped_at_s"] = self.pcp.cap_s
        if getattr(self, "pcp_stop_error", None):
            part["stop_error"] = self.pcp_stop_error
        if self.pcp.spend is not None:
            part["spend"] = self.pcp.spend
        out = {"perception_part": part, "perception_connections": dict(self.perception_route)}
        if self.part_refused:
            out["part_refused"] = self.part_refused
        return out


SELF_MEASURED = ("turn_scale",)       # the procedures whose own sensors are their reference: the truth is shown beside them only


class CalibrationWatch:
    """The truth over one calibration (contract 1.3): sampled from the call that starts it, read at the marks the navigator names when
    it is done. The reference a procedure is evaluated by: how far the robot went between its first mark and its last, by the host's truth."""

    def __init__(self, host):
        self.log = TruthLog()
        self.sampler = Sampler(host, on_sample=lambda s: self.log.add(s.wall_ns, s.pose, s.z, s.quat)).start()
        self.reference, self.stopped = None, False     # the reference kept once worked out: a second poll of the same end answers the same

    def reference_of(self, marks: list) -> dict | None:
        if self.reference is None:
            a, b = (self.log.nearest(marks[0]["wall_ns"]), self.log.nearest(marks[-1]["wall_ns"])) if len(marks) >= 2 else (None, None)
            if a is None or b is None:
                return None
            self.reference = {"by": "truth", "distance_m": round(math.dist(a["pose"][:2], b["pose"][:2]), 4), "from": a["pose"][:2],
                              "to": b["pose"][:2]}
        return self.reference

    def check_of(self, marks: list) -> dict | None:
        """What the truth says the robot turned over each pair of marks `<name>-start` and `<name>-end`: shown beside a procedure that measures its turns by itself, never what
        its value is worked out from."""
        turns = {}
        for a, b in zip(marks, marks[1:]):
            if a["name"].endswith("-start") and b["name"] == a["name"].removesuffix("start") + "end":
                turned = self.log.turned(a["wall_ns"], b["wall_ns"])
                if turned is not None:
                    turns[a["name"].removesuffix("-start")] = round(math.degrees(turned), 2)
        return {"by": "truth", "turned_deg": turns} if turns else None

    def stop(self) -> None:
        if not self.stopped:
            self.stopped = True
            self.sampler.stop()


class NavRunner:
    _starts = 0                # how many navigators this referee has started
    placing = False             # True while the navigator is stopped for a restart of the simulator (runner.place): its methods answer {error: placing}
    check: dict | None = None         # what the truth says of a procedure that measures by itself, kept for later polls
    placement: dict | None = None     # runner.place's state, the one `runner.status` keeps (None until the first)
    host_service: HostService | None = None
    reader: str | None = None           # the reader's control address (set at start): the referee records for each goal over it
    perception_off: str | None = None   # why the perception process is off, when its row says so (no process runs; set at start)
    perception: dict | None = None      # the perception process's row (set at start): a second controller per goal, a second count, a check after it (RFC-0053 3.3)
    live = False                        # the navigator draws its own map (RFC-0069): the mapping process runs beside it
    mapper = None                       # that process (mapperproc.Mapper), None unless `live`
    listen_port: int | None = None      # the referee's own TCP port (set by the server that answers on it): the navigator may not connect to it either

    def __init__(self, host, data: Path, out: Path, scene: str = "apartment", client: str = "outpost-runner referee",
                 robot_socket: Path | None = None, rtf_low: float = RTF_LOW, depth_impairment: int | None = None,
                 host_service: str | None = None, no_truth: bool = False,
                 scene_root: Path | None = None, face: Path | None = None, reader_routes: tuple = (), reader: str | None = None,
                 perception: dict | None = None, inputs: bool = False):
        self.inputs = inputs                                    # --inputs: each navigator this starts keeps what it is told in a file of its own (RFC-0067)
        self.no_truth = no_truth                                # --no-truth: the simulator's truth port is not read, as on a real robot (also after a restart)
        self.truth_known = outpost_host.truth_address(host)    # kept when the truth is not read: the connections to it are still counted (ADR-0022)
        host = blind(host) if no_truth else host
        self.rtf_low = rtf_low                                  # the real-time factor under which a run has no verdict (--rtf-low)
        self.robot_name = robots.get().NAME                     # read once, at start: robots.get() exits on a bad name, a server must not
        api_cmd = robots.navigator_command("NAVIGATOR_API")     # a robot with no navigator (the NXT) is refused here, before anything starts
        profile = robots.profile_source(self.robot_name)        # resolved first: a named version that does not exist refuses here
        self.scene = scenefile.load(scene, scene_root) if scene_root else scenefile.load(scene)      # the scene's drops, for the truth guard: none, the server does not start
        self.evaluator_scene = scenefile.describe(self.scene.path)
        self.has_truth = outpost_host.has_truth(host)                  # the host kind's one signal: none, no sampler, no camera, no truth guardrails
        self.variant = robots.variant(host, self.robot_name)    # the navigator's and the evaluator's: one
        if host.kind == "real" and self.variant != "real":
            raise ValueError(f"a real robot's host with the profile variant {self.variant!r} (the installation's robots.{self.robot_name}.variant): a real robot's run is "
                             f"the real variant's, never recorded as a simulator's; remove the key or set it to real")
        if depth_impairment is not None and self.variant != "sim":
            raise ValueError(f"--depth-impairment is the simulator's: the {self.variant!r} robot's depth frames are not impaired")
        self.depth_impairment = depth_impairment                # every goal's navigator runs with it (its seed), and every run records it
        self.host, self.data, self.out = host, Path(data), Path(out)
        scenefile.provide(self.scene, self.data)                # the Observatory draws the scene the run was evaluated in, with no manual step
        self.out.mkdir(parents=True, exist_ok=True)
        self.payload_data = self.out / "payload-data"           # the navigator's own runs: not the Observatory's data folder
        self.dir = Path(tempfile.mkdtemp(prefix="nr-"))         # short: a unix socket path is limited to ~100 bytes
        self.sock = self.dir / "api.sock"
        self.goal: GoalWatch | None = None
        self.calibration: CalibrationWatch | None = None
        self.goals = 0
        self.route = {"checks": 0, "max": None}
        camera = outpost_host.socket(host, "camera")                 # a kind with no camera socket: no camera, as with no truth
        # `face`: the camera socket the host service serves itself (its `outpost-runner face`, for a robot with a reader, VIEWER-PLATFORM-PLAN step 4): nothing is served here,
        # and nothing of it is stopped here. With none (every robot with no reader) the camera is this process's thread, as it always was.
        self.face = face if self.has_truth and camera is not None else None
        self.camera = CameraServer(host, camera).start() if self.has_truth and camera is not None and self.face is None else None
        self.camera_path = self.face or (self.camera.path if self.camera else None)       # what the navigator is handed as --camera
        self.reader = reader                                    # the reader's control address: the referee records for each goal over it (libs/runner/CONTRACT.md, "The hand-off"); None: no reader
        self.perception_off = hostsession.perception_off(perception)       # an off row (no gateway block, a model the block lacks): no process runs, the goals that do not need one run and say so
        self.perception = None if self.perception_off else perception     # the perception process's row (RFC-0053 3.3), a key of its own: the referee records it as a second controller; None: no such process
        self.reader_routes = tuple(reader_routes)               # a reader's addresses (ADR-0022): the navigator's connections to them are counted with the truth's, expected 0
        robot = self.robot_socket = robot_socket or robots.gate_socket(host)     # the installation's gate, where Mission Control's is
        # the map socket is the robot's localisation's: asked of the host (and refused, naming it, when the host has none) only when the
        # profile names a map source; a robot that knows its pose and no map is given none, and the depth socket stays required
        mapped = ["--map", str(outpost_host.require_socket(host, "map"))] if robots.declares_map(self.variant) else []
        self.scene_id, self.client, self.profile_file = scene, client, profile
        self.models_folder = robots.models_folder()              # the installation's, handed on as --models: the navigator never reads the installation
        self.host_service = HostService(host_service) if host_service else None
        self._cmd_tail = ["--robot", str(robot), "--depth", str(outpost_host.require_socket(host, "depth"))] + mapped + \
            (["--view", str(outpost_host.require_socket(host, "view"))] if robots.takes_views(self.variant) else [])
        self._place_lock = threading.Lock()
        self.live = False               # the navigator runs on a map the robot draws itself, with the mapping process beside it (RFC-0069); a goal's `map_mode: live` begins it
        self.mapper: mapperproc.Mapper | None = None
        self.map_start: list | None = None      # where a simulated robot stood when its map began
        self.map_sock = self.dir / "map.sock"
        self.log = open(self.out / "navigator.log", "a")
        self.proc = None
        self._rpc_lock = threading.Lock()
        self.rpc = None
        self._api_cmd = api_cmd
        try:
            self._start_navigator()
        except BaseException:
            self.close()
            raise

    def _tail(self) -> list:
        """The sockets the navigator is handed. On a map the robot draws itself: the robot's, the depth's, the mapping process's as `--map` (never the host's map socket) and, for a localisation that reads them, the view socket."""
        if not self.live:
            return self._cmd_tail
        return ["--robot", str(self.robot_socket), "--depth", str(outpost_host.require_socket(self.host, "depth")), "--map", str(self.map_sock)] + \
            (["--view", str(outpost_host.require_socket(self.host, "view"))] if robots.takes_views(self.variant, self.robot_name, live=True) else [])

    def _command(self) -> list:
        return self._api_cmd + self._tail() + \
            ["--bind", str(self.sock), "--client", self.client, "--data", str(self.payload_data), "--out", str(self.out), "--scene", self.scene_id,
             "--variant", self.variant] + \
            (["--camera", str(self.camera_path)] if self.camera_path else []) + \
            ["--profile", str(self.profile_file)] + (["--depth-impairment", str(self.depth_impairment)] if self.depth_impairment is not None else []) + \
            models_options(self.models_folder) + perception_options(hostsession.perception_socket(self.perception)) + \
            (["--clock", str(self.clock_socket)] if self.clock_socket else []) + (["--inputs", str(self.out / f"inputs-{self._starts}.jsonl")] if self.inputs else [])

    def _start_navigator(self) -> None:
        """The navigator API as its own process, with only the robot's sockets and the camera's, and its `hello` checked (another major version of
        the contract is refused before it serves). Started again by a placement, after the simulator restarted."""
        self._starts += 1
        env = navigator_env(self.log)                           # only the listed names (runfile.childenv); the names left out go to navigator.log
        refused = None
        if self.live:                                           # the mapping process just before the navigator that reads it
            try:
                self._start_mapper(env)
            except mapperproc.MapperRefused as exc:
                self.live, refused = False, exc                 # never a navigator that draws a map with none behind it: it runs as it does for a known map, and the goal is refused with the process's own line
        try:
            self.proc = subprocess.Popen(self._command(), stdout=self.log, stderr=subprocess.STDOUT, env=env, start_new_session=True)
            self._connect()
            self.hello = check_hello(self.api("hello"))
        except BaseException:
            self._stop_mapper()                                 # a navigator that did not start leaves no mapping process behind it
            self.live = False
            raise
        if refused is not None:
            raise refused

    def _start_mapper(self, env: dict) -> None:
        """`outpost-mapping serve` on the robot's socket and the host's view socket, with the profile and nothing else of the host's: not the truth's address, not the scene, not the image socket."""
        try:
            profile = resolve(Path(self.profile_file))
            sensor = next((n for n, b in (load_profile(profile, self.variant).get("sensors") or {}).items() if isinstance(b, dict) and b.get("kind") == "depth_image"), None)
            cmd = mapperproc.command(profile, self.variant, self.robot_socket, outpost_host.require_socket(self.host, "view"), self.map_sock, sensor, self._map_input())
        except Exception as exc:        # noqa: BLE001 - a profile or a host that cannot name what the process needs: said as the process's own refusal
            raise mapperproc.MapperRefused(f"{type(exc).__name__}: {exc}") from None
        self.mapper = mapperproc.Mapper(cmd, self.map_sock, self.out / "mapping.log", env).start()
        stood = self._stood() if self.has_truth else None       # the referee's read, for its record alone: where the map's frame lies in the home
        self.map_start = [round(float(v), 4) for v in stood[1]] if stood else None

    def _map_input(self) -> Path:
        """A new file for what this mapper is given: one a start, never over an earlier one."""
        n = 1
        while (at := self.out / f"mapping-in-{n}.jsonl").exists():
            n += 1
        return at

    def _stop_mapper(self) -> None:
        if self.mapper is not None:
            self.mapper.stop()
            self.mapper = None

    def _stop_navigator(self) -> None:
        if self.rpc is not None:
            self.rpc.close()
            self.rpc = None
        if self.proc is not None and self.proc.poll() is None:
            self.proc.terminate()
            try:
                self.proc.wait(10)
            except subprocess.TimeoutExpired:
                self.proc.kill()
                self.proc.wait(5)
        self.sock.unlink(missing_ok=True)
        self._stop_mapper()                                     # just after the navigator that read it

    def _connect(self) -> None:
        end = time.monotonic() + STARTED_S
        while True:
            if self.proc.poll() is not None:
                raise RuntimeError(ended("the navigator API", self.proc.returncode, self.out / "navigator.log", hostsession.perception_socket(self.perception)))
            try:
                self.rpc = Rpc(self.sock, timeout=300.0)
                return
            except OSError:
                if time.monotonic() > end:
                    raise RuntimeError(f"the navigator API did not answer on {self.sock} within {STARTED_S:.0f} s") from None
                time.sleep(0.2)

    def api(self, method: str, params: dict | None = None) -> dict:
        if self.proc.poll() is not None:
            raise RuntimeError(f"the navigator API died (exit {self.proc.returncode}): see {self.out / 'navigator.log'}")
        return self.rpc.call(method, params)

    def read(self, method: str, params: dict | None = None) -> dict:
        """A read (the map, what the navigator sees) on a connection of its own: the navigator API serves each connection on its
        own thread, so a slow read (mapd restarting) never holds a goal.start or a cancel queued behind it."""
        if self.proc.poll() is not None:
            raise RuntimeError(f"the navigator API died (exit {self.proc.returncode}): see {self.out / 'navigator.log'}")
        rpc = Rpc(self.sock, timeout=30.0)
        try:
            return rpc.call(method, params)
        finally:
            rpc.close()

    def scene_map(self) -> dict:
        """The scene as the map a `map_mode: scene` goal is handed (scenemode.hand_over: the same file), as an occupancy grid for a page to draw
        before any goal runs. The runner's alone, like the conversion: the navigator is not asked, and a host with no truth has no scene to give."""
        refused = scenemode.refusal({"map_mode": "scene", "kind": "point"}, self.has_truth)
        if refused:
            return {"error": refused}
        evaluator = robots.read_profile(registry.profile_file(self.robot_name), self.variant)
        try:
            _, record = scenemode.hand_over({}, self.scene, self.evaluator_scene["checksum"], evaluator, self.out / "scene-maps")
            g = gridfile.read(record["map_path"])
        except (LookupError, ValueError, OSError) as exc:
            return {"error": {"code": "bad_map_mode", "message": f"the scene cannot be made a map for this robot: {exc}"}}
        return {"kind": "occupancy_grid", "resolution_m": g.resolution_m, "origin": list(g.origin), "width": g.width, "height": g.height,
                "data": [100 if c == "#" else 0 if c == "." else -1 for c in g.cells], "frame": "site", "version": 0,
                "scene": record["scene"], "scene_sha256": record["scene_sha256"], "band_m": record["band_m"]}

    def call(self, method: str, p: dict):
        if method == "runner.status":
            last = self.goal.summary() if self.goal else None
            if last is not None and not self.goal._done.is_set():
                last = {**last, "state": "running"}     # the watch has not seen the goal end: what the host service reads to refuse a place or a down
            return {"navigator_pid": self.proc.pid, "truth_connections": dict(self.route), "goals": self.goals, "last_goal": last,
                    "placement": dict(self.placement) if self.placement else None}
        if method == "runner.place":
            return self.place(p)
        if self.placing:
            return {"error": {"code": "placing", "message": "the simulator is being restarted at the start pose and the navigator with it: ask runner.status "
                                                               "until its placement is `placed`"}}
        if method == "runner.truth":
            return self.truth_now()
        if method == "runner.posture":
            return self.posture_now()
        if method == "runner.picture":
            return self.picture(str(p.get("sha256")))
        if method == "runner.look":
            return self.look(p.get("names"))
        if method in READS:
            return self.read(method, p)
        if method == "scene.map":
            return self.scene_map()
        if method == "goal.status" and self.goal is not None:
            self.goal.check_clock()         # before the answer: a client that reads the run's end has read its rtf_low too
        if method.startswith("calibration."):
            return self._calibrate(method, p)
        if method != "goal.start":
            reply = self.api(method, p)
            if method == "goal.status" and self.goal is not None and isinstance(reply, dict) and "state" in reply:
                if reply["state"] in ENDS:
                    self.goal.saw_end(reply["state"])      # before the answer: whoever reads the end reads it ended here too
                elif self.goal.pcp is not None:
                    self.goal.pcp.ask_live()
                if self.goal.pcp is not None and self.goal.pcp.spend is not None:        # the runner's own fact of the goal (contract 1.16): the navigator is not told of money
                    reply = {**reply, "progress": {**(reply.get("progress") or {}), "spend": self.goal.pcp.spend}}
            return reply
        if not self.clock_socket:
            return self._start(p, time)
        clock = steppedclock.Remote(self.clock_socket)      # one for each goal: a placement restarts the program that serves it
        clock.expect(STARTER)
        clock.join(STARTER, drives=True)
        try:
            return self._start(p, clock)
        finally:
            clock.leave()

    @property
    def clock_socket(self) -> Path | None:
        """A stepped run's clock (RFC-0062), served by the simulator's gate program; None on real time."""
        return getattr(getattr(self, "host", None), "clock_socket", None)

    def _start(self, p: dict, clock) -> dict:
        """`goal.start`. On a stepped clock this thread is a member that drives, so the clock goes on; the goal's watch takes over before it leaves."""
        own_map = robots.live_localisation(self.variant, self.robot_name) is not None
        refused = scenemode.refusal(p, self.has_truth, own_map)      # before the last goal is closed, a profile is read or a file written
        if refused:
            return {"error": refused}
        want_live = p.get("map_mode") == scenemode.LIVE
        refused = self._map_kept_refusal(p, want_live)
        if refused:
            return {"error": refused}
        refused = self._free_box_refusal(p)
        if refused:
            return {"error": refused}
        budget = p.get("budget") if isinstance(p.get("budget"), dict) else {}
        usd = budget.get("usd")
        if usd is not None and (isinstance(usd, bool) or not isinstance(usd, (int, float)) or not 0 <= usd < float("inf")):
            return {"error": {"code": "bad_goal", "message": f"budget.usd is what the goal may spend, in dollars, 0 or more, not {usd!r}"}}
        if "usd" in budget:             # the perception process's alone (contract 1.16): the navigator never sees it
            p = {**p, "budget": {k: v for k, v in budget.items() if k != "usd"} or None}
        if usd is None and not hostsession.needs_perception(p):         # it asks for no pictures: it pays for none
            usd = 0.0
        p = self._measured_start(p)
        switching = own_map and want_live != self.live
        if switching and self._goal_running():          # the localisation is chosen when the navigator starts: a change is a restart, and never under a goal
            return {"error": {"code": "goal_running", "message": "a goal is running: this goal draws its map "
                              f"{'itself' if want_live else 'no more'}, which restarts the navigator, and that waits for the goal's end"}}
        if self.goal is not None:
            self.goal.finish()          # (the navigator API refuses a second goal while one runs: this one is over)
            self._merge(self.goal.route)
        if switching or (want_live and (self.mapper is None or not self.mapper.alive())):
            refused = self._set_live(want_live)
            if refused:
                return {"error": refused}
        # the evaluator reads the profile again at each goal, from the one source the navigator reads it from (the installation's
        # version, or the robot's own): a version chosen since applies to both from this goal (the operator's decision e)
        evaluator = robots.read_profile(registry.profile_file(self.robot_name), self.variant)   # errors are the caller's answer, never an exit
        map_record = None
        if want_live:           # no map is given: the navigator draws its own with the mapping process, and the run says what localisation and what mapper drew it (contract 1.18)
            p = {k: v for k, v in p.items() if k not in ("map_mode", "start_pose")}       # nor where it stands in a home it does not know (ADR-0022): a start pose is the simulator's
            map_record = {"mode": scenemode.LIVE, "start": self.map_start, "localisation": robots.localisation_used(self.variant, self.robot_name, live=True), "mapper": self.mapper.record()}
        elif p.get("map_mode") is not None:       # `scene` (refusal passed it): the runner converts the scene, the navigator is handed a file (RFC-0040 3.5)
            try:
                p, map_record = scenemode.hand_over(p, self.scene, self.evaluator_scene["checksum"], evaluator, self.out / "scene-maps")
            except (LookupError, ValueError, OSError) as exc:     # SceneError, GridFileError are ValueErrors
                return {"error": {"code": "bad_map_mode", "message": f"the scene cannot be made a map for this robot: {exc}"}}
        asked = unchecked(self.has_truth, (p.get("conditions") or {}).get("guardrails") or [])
        part = pcp = None
        stood = []
        on = () if clock is time else (clock,)      # a stepped run's readings are on its clock
        failed = hostsession.perception_failure(self.perception)
        if self.perception_off and hostsession.needs_perception(p):
            return {"error": {"code": "perception_off", "message": f"this goal needs perception and the perception process is off: {self.perception_off}"}}
        if failed:                  # a goal on a robot whose perception process is not running is refused, never run without it (RFC-0053 3.3)
            return {"error": {"code": "reader_refused", "message": failed}}
        if self.reader:             # before the navigator is asked, so the recording covers the goal's first record; refused, never skipped (RFC-0053 Q2)
            try:
                part = PartRecording(self.reader, hz=rate_of(self.variant, evaluator)).start()
            except (PartRefused, ValueError) as exc:
                return {"error": {"code": "reader_refused", "message": str(exc)}}
        if self.perception and self.has_truth:      # the robot stands until the goal starts, and the process captures its first frame when its recording starts, before the sampler's first sample: a read of
            stood.append(self._stood(*on))             # the truth before and one after place that frame (the referee's read; the navigator and the process are given nothing, ADR-0022)
        if self.perception:         # the second controller (RFC-0053 1.4, 3.3): its own seam, its own `held` refusal; the first is given back when this one refuses
            try:
                pcp = PartRecording(self.perception["control"], what="perception process", max_s=time_of(p), max_usd=usd, cap_s=None, names=names_of(p)).start()
            except (PartRefused, ValueError) as exc:
                if part is not None:
                    part.stop()
                return {"error": {"code": "reader_refused", "message": str(exc)}}
            if self.has_truth:
                stood.append(self._stood(*on))
        # told to the navigator (contract 1.2), which raises one anomaly each; a 1.1 navigator ignores the field and raises none
        try:
            with steppedclock.lent(clock, steppedclock.NAV_REQUEST):       # the navigator waits for the robot's first state before it answers
                reply = self.api("goal.start", {**p, "not_enforced": asked} if asked else p)
        except BaseException:
            for each in (part, pcp):
                if each is not None:
                    each.stop()
            raise
        if not (isinstance(reply, dict) and reply.get("run_key")):
            for each in (part, pcp):        # the navigator refused the goal: nothing runs, the controllers are given back
                if each is not None:
                    each.stop()
            part = pcp = None
        if isinstance(reply, dict) and reply.get("run_key"):
            guardrails = (p.get("conditions") or {}).get("guardrails") or []
            theirs = reply.get("profile")
            try:
                self.goal = GoalWatch(self, reply["run_key"], guardrails, evaluator, theirs, **({"spec": p} if hostsession.needs_perception(p) else {}), **({"part": part} if part is not None else {}),
                                      **({"perception_part": pcp, "perception": self.perception, "stood": [s for s in stood if s]} if pcp is not None else {}),
                                      **({"perception_off": self.perception_off} if self.perception_off else {}),
                                      **({"map_record": map_record} if map_record else {}), **({"clock": clock} if clock is not time else {})).start()
            except (Exception, SystemExit) as exc:      # SystemExit: robots.get() exits. A goal the navigator started must not run with no one watching it
                for each in (part, pcp):
                    if each is not None:
                        each.stop()
                try:
                    self.api("goal.cancel")
                except Exception:           # noqa: BLE001 - the navigator API gone: the gate stops the robot
                    pass
                raise RuntimeError(f"the runner could not watch {reply['run_key']}, so it is cancelled: {type(exc).__name__}: {exc}") from None
            if map_record:
                reply = {**reply, "map": map_record}
            self.goals += 1
            if theirs and theirs.get("checksum") and theirs["checksum"] != evaluator.meta["checksum"]:
                # a version chosen between the two reads: never evaluated by other numbers than it runs; the run is cancelled
                self.api("goal.cancel")
                raise RuntimeError(f"the navigator started {reply['run_key']} on profile {theirs['checksum'][:15]}… (version "
                                   f"{theirs.get('version')}), the runner read {evaluator.meta['checksum'][:15]}… (version "
                                   f"{evaluator.meta['version']}): the profile changed while the goal started; it is cancelled, "
                                   f"start it again")
        return reply

    def _goal_running(self) -> bool:
        return self.goal is not None and not self.goal._done.is_set() and self.api("goal.status").get("state") == "running"

    def _map_kept_refusal(self, p: dict, want_live: bool) -> dict | None:
        """A real robot is placed by hand and its map is never begun again by a side effect (RFC-0069 section 5): a goal that names a start pose while the map is being drawn, or that
        names no `map_mode: live` and so would end it, is refused `new_map_not_asked`. The only way to begin a new one there is `runner.place {new_map: true}` (`place`). A simulated robot
        is placed by the simulator's restart, which begins a new map by itself."""
        if self.has_truth or not self.live:
            return None
        if want_live and p.get("start_pose") is None:
            return None
        why = ("names a start pose, which would put the robot at a place the map being drawn does not have" if want_live
               else "names no `map_mode: live`, which would end the map being drawn")
        return {"code": "new_map_not_asked", "message": f"a map is being drawn on this real robot, and this goal {why}: a new map there is begun only by `runner.place {{new_map: true}}` (the robot "
                                                       f"is placed by hand, and nothing begins a map by a side effect)"}

    def _set_live(self, live: bool) -> dict | None:
        """Restart the navigator, and the mapping process beside it, for a map the robot draws (`live`) or for a known one; no goal runs. None, or the refusal: a mapping process that cannot start
        gives the goal its own last line as the reason, and the navigator is left running as for a known map."""
        with self._place_lock:
            if self.placing:
                return {"code": "placing", "message": "the simulator is being restarted at the start pose and the navigator with it: ask runner.status until its placement is `placed`"}
            if live and self.live and self.mapper is not None and not self.mapper.alive():
                return {"code": "mapper_refused", "message": self.mapper.last_line() or "the mapping process has ended"}
            self._calibration_stop()
            self._stop_navigator()
            self.live = live
            try:
                self._start_navigator()
            except mapperproc.MapperRefused as exc:
                return {"code": "mapper_refused", "message": str(exc)}
        return None

    def truth_now(self) -> dict:
        """`runner.truth`: the simulator's truth now, `{pose: [x, y, yaw]}`, read by the referee, which holds the truth port's token (ADR-0022; the host service gives
        it to no one else). For a test or a tool that must see where the simulator put the robot: the navigator is not behind this method, and the count of its
        connections to the truth is not touched."""
        if not self.has_truth:
            return {"error": {"code": "no_truth", "message": "this host has no truth to read: a real robot's, or a referee started with --no-truth"}}
        try:
            reader = outpost_host.truth_reader(self.host)
            try:
                return {"pose": [round(float(v), 4) for v in reader.read()[0]]}
            finally:
                reader.close()
        except (OSError, ValueError) as exc:
            return {"error": {"code": "truth_unreadable", "message": f"the truth cannot be read now: {exc}"}}

    def _stood(self, clock=time) -> tuple | None:
        """One read of the truth for the log, `(wall_ns, pose, z, quat, sim_time)`, or None when it cannot be read (the sampler's samples are then all the log has)."""
        try:
            reader = outpost_host.truth_reader(self.host)
            try:
                pose, z, quat, sim_time = reader.read()[:4]
            finally:
                reader.close()
        except (OSError, ValueError):
            return None
        return clock.time_ns(), pose, z, quat, sim_time

    def picture(self, sha: str) -> dict:
        """`runner.picture`: a thing's small picture by the checksum a sighting's evidence names, from the camera process's control seam, which holds it; no render and no model is asked. The
        referee answers it itself: the navigator gets no picture (ADR-0022, RFC-0053)."""
        if not self.perception:
            return {"sha256": sha, "png": None}
        got = self._ask_perception("picture", {"sha256": sha})
        return got["result"] if "result" in got else {"error": {"code": "picture_unreadable", "message": f"the camera process gave no picture: {got['error']}"}}

    def look(self, names) -> dict:
        """`runner.look`: what the camera sees by name, for a person who watches the live picture: the camera process's latest boxes of the robot's own model, a goal's answers while one asks (`look`; nothing is
        recorded). The referee answers it itself: the navigator gets neither the boxes nor the question."""
        if not (self.perception and self.perception.get("look")):
            return {"status": "off", "boxes": []}
        got = self._ask_perception("look", {"names": names} if names else {})
        return got["result"] if "result" in got else {"error": {"code": "look_unreadable", "message": f"the camera process did not say what it sees: {got['error']}"}}

    def _ask_perception(self, method: str, params: dict) -> dict:
        """`{result}` of one call of the camera process's control seam, or `{error: why}`."""
        try:
            host, _, port = self.perception["control"].rpartition(":")
            with socket.create_connection((host, int(port)), timeout=2.0) as sock:
                sock.sendall((json.dumps({"jsonrpc": "2.0", "id": 1, "method": method, "params": params}) + "\n").encode())
                with sock.makefile("r") as answer:
                    reply = json.loads(answer.readline())
            return {"result": reply["result"]} if "result" in reply else {"error": str((reply.get("error") or {}).get("message"))}
        except (OSError, ValueError, KeyError, AttributeError) as exc:
            return {"error": f"{type(exc).__name__}: {exc}"}

    def posture_now(self) -> dict:
        """`runner.posture`: the chassis's posture now, read by the referee like `runner.truth` (the token is its alone): the tilt, its peaks and each drive element's floor contact since the
        first read, and the centre of mass and tipping lines, for RFC-0039's payload check (R7). Only a LEGO robot's gate serves one; the navigator is not behind this method."""
        if not self.has_truth:
            return {"error": {"code": "no_truth", "message": "this host has no truth to read: a real robot's, or a referee started with --no-truth"}}
        try:
            return outpost_host.posture(self.host)
        except (OSError, ValueError) as exc:
            return {"error": {"code": "posture_unreadable", "message": f"the posture cannot be read now: {exc}"}}

    def place(self, p: dict) -> dict:
        """`runner.place {start_pose?, scene?}` (ADR-0040 decision 3): the robot is put at `start_pose` (the site frame, which for a simulated robot is the
        scene's) by a restart of the simulator, a clean run. Answered at once with the `placement` (`runner.status` has it, and is how a caller waits):

          placing   the navigator is stopped, the host service restarts the simulator at the pose, the navigator starts again; its methods answer
                    {error: placing} meanwhile
          placed    the simulator stands at the pose: `truth_pose` is its truth read once, before any goal (the referee may read it; the count of the
                    navigator's connections to it is the navigator's alone)
          failed    `reason` says why, `code` the host service's (`cannot_place`: the duck's simulator takes no start; `no_host_service`...)
          by_hand   a host with no truth (a real robot): the operator placed it there, `start_pose` keeps RFC-0036's meaning

        A goal with no start_pose never calls this: it continues where the robot stands. Refused with an {error} and no placement: bad params, a
        placement in progress (`placing`), a goal running (`goal_running`)."""
        start, scene, new_map = p.get("start_pose"), p.get("scene"), p.get("new_map", False)
        if new_map not in (True, False):
            return {"error": {"code": "bad_place", "message": f"new_map is true or false, not {new_map!r}"}}
        if start is None and scene is None and not new_map:
            return {"error": {"code": "bad_place", "message": "runner.place needs a start_pose {x, y, yaw}, a scene, or both"}}
        if new_map and not self.live:
            return {"error": {"code": "bad_place", "message": "new_map begins a new map of the robot's own, and none is being drawn: a goal with `map_mode: live` begins the first"}}
        if start is not None and not (isinstance(start, dict) and all(isinstance(start.get(k), (int, float)) and not isinstance(start.get(k), bool)
                                                                      and math.isfinite(start[k]) for k in ("x", "y", "yaw"))):
            return {"error": {"code": "bad_place", "message": f"start_pose is {{x, y, yaw}} in metres and radians, not {start!r}"}}
        if scene is not None and not isinstance(scene, (dict, str)):
            return {"error": {"code": "bad_place", "message": "scene is a scene's JSON (an object) or the path of a scene file"}}
        with self._place_lock:
            if self.placing:
                return {"error": {"code": "placing", "message": "a placement is in progress"}}
            if self.goal is not None and not self.goal._done.wait(1.0):      # a goal that just ended is seen by its watch within WATCH_S
                return {"error": {"code": "goal_running", "message": "a goal is running: cancel it before the robot is placed"}}
            pose = {k: float(start[k]) for k in ("x", "y", "yaw")} if start is not None else None
            if not self.has_truth and self.live and start is not None and not new_map:
                # a real robot is placed by hand and nothing here restarts: the map being drawn would go on from a place it was not drawn at, and beginning a new one is a thing to ask for
                return {"error": {"code": "new_map_not_asked", "message": "a map is being drawn on this real robot and a placement by hand would put it where the map was not drawn: "
                                                                          "ask `runner.place {start_pose, new_map: true}` to begin a new map there, or place it at no pose and keep this one"}}
            if not self.has_truth and new_map:
                self._calibration_stop()
                self._stop_navigator()          # the navigator and the mapping process, both: the new map begins with a new belief
                try:
                    self._start_navigator()
                except mapperproc.MapperRefused as exc:
                    return {"error": {"code": "mapper_refused", "message": str(exc)}}
                self.placement = {"state": "by_hand", "pose": pose, "truth_pose": None, "reason": None, "code": None, "new_map": True}
                return dict(self.placement)
            if not self.has_truth:
                self.placement = {"state": "by_hand", "pose": pose, "truth_pose": None, "reason": None, "code": None}
                return dict(self.placement)
            adopted = None
            if scene is not None:
                try:
                    adopted = self._scene_of(scene)
                except (scenefile.SceneError, OSError, ValueError) as exc:
                    return {"error": {"code": "bad_scene", "message": f"the scene cannot be read: {exc}"}}
            self.placement = {"state": "placing", "pose": pose, "truth_pose": None, "reason": None, "code": None}
            self.placing = True
            answer = dict(self.placement)
        threading.Thread(target=self._place, args=(pose, scene, adopted), name="nav-place", daemon=True).start()
        return answer

    def _scene_of(self, scene) -> "scenefile.Scene":
        """The scene a placement names, read: a path, or the scene's JSON by content (kept under `--out`, where `scenefile.read` wants a folder named
        by the scene's id)."""
        if isinstance(scene, str):
            return scenefile.read(Path(scene).expanduser())
        scene = scenefile.with_content_id(scene)       # named by a checksum of what was sent, not by what the sender called it
        path = self.out / "placed-scenes" / scene["id"] / "scene.json"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(scene))
        return scenefile.read(path)

    def _place(self, pose: dict | None, scene, adopted) -> None:
        """The placement's work, on its own thread: ask the host service first (a refusal stops nothing), stop the navigator while the simulator
        restarts under it, read the truth once, start the navigator again."""
        def end(state: str, code: str | None = None, reason: str | None = None, truth: list | None = None) -> None:
            self.placing = False       # before the state is published: a caller that reads `placed` and calls the navigator is never told `placing`
            self.placement = {"state": state, "pose": pose, "truth_pose": truth, "code": code, "reason": reason}

        stopped = False         # the navigator is stopped, and a failure from here on starts it again: the robot is never left without one
        try:
            try:
                if self.host_service is None:
                    raise PlaceRefused("no_host_service", "this referee was not started by a host service (--host-service): nothing here can restart "
                                                          "the simulator at a start pose")
                self._service_idle()
                self.host_service.place(self.robot_name, [pose["x"], pose["y"], pose["yaw"]] if pose else None, scene)
            except PlaceRefused as exc:
                return end("failed", exc.code, f"{exc.code}: {exc.message}")
            self._calibration_stop()
            self._stop_navigator()
            stopped = True
            st = self.host_service.wait(self.robot_name, PLACE_STALL_S, on_status=self._show_progress)
            if st.get("state") != "up":
                return end("failed", "place_failed", f"place_failed: the host service ended {self.robot_name} {st.get('state')}: {st.get('reason')}"
                           + self._restart_after_timeout())
            self._refresh_host()
            truth = self._read_truth()
            if adopted is not None:
                self._adopt_scene(adopted)
            stopped = False         # from here the navigator's own start is the step that fails, and is not tried twice
            self._start_navigator()
            end("placed", truth=truth)
        except PlaceRefused as exc:
            reason = f"{exc.code}: {exc.message}"
            if stopped:
                reason += self._restart_after_timeout()
            end("failed", exc.code, reason)
        except Exception as exc:        # noqa: BLE001 - the placement's failure, said where Mission Control reads it
            say(f"placing failed: {type(exc).__name__}: {exc}")
            end("failed", type(exc).__name__, f"{type(exc).__name__}: {exc}" + (self._restart_after_timeout() if stopped else ""))
        finally:
            self.placing = False

    def _show_progress(self, st: dict) -> None:
        """The host service's progress step into the placement while it places: Mission Control gives a placement up when nothing in it has moved for a stall,
        and the referee's `placing` alone never moves."""
        progress = st.get("progress")
        if progress and self.placing and self.placement and self.placement.get("state") == "placing":
            self.placement = {**self.placement, "progress": dict(progress)}

    def _service_idle(self) -> None:
        """A place the service is still working on (the referee gave up on it) is waited for before another is asked: it would be refused `busy`."""
        self.host_service.follow(self.robot_name, PLACE_STALL_S, lambda st: st.get("op") != "place", 0.3)

    def _restart_after_timeout(self) -> str:
        """A placement failed with the navigator stopped (it ran out of time, the host service ended the robot `failed`, the truth could not be read): it is
        started again, so the robot is not left without one; what that says is added to the reason."""
        try:
            self._start_navigator()
            return "; the navigator was started again"
        except Exception as exc:        # noqa: BLE001 - said in the reason, the robot stays as it is
            return f"; the navigator could not be started again: {type(exc).__name__}: {exc}"

    def _measured_start(self, p: dict) -> dict:
        """ADR-0040 amendment 3: a goal whose start_pose is the pose this runner placed the robot at is given to the navigator with the truth read once the placement
        settled, for every kind: no simulator stands exactly at the pose asked, and the start the navigator is told is where the robot is."""
        placed, start = self.placement, p.get("start_pose")
        if not (placed and placed.get("state") == "placed" and placed.get("truth_pose") and placed.get("pose") and isinstance(start, dict)):
            return p
        if any(abs(float(start.get(k, math.nan)) - placed["pose"][k]) > 1e-6 for k in ("x", "y", "yaw")):
            return p
        x, y, yaw = placed["truth_pose"]
        return {**p, "start_pose": {**start, "x": x, "y": y, "yaw": yaw}}

    def _refresh_host(self) -> None:
        """The simulator host as the service describes it after the restart: a kind that restarts the simulator may take other ports (the duck's body server does), and
        the truth reads and the connection count below look at the host's address."""
        try:
            from outpost_runner import hostsession
            row = hostsession.pick(self.robot_name, None, self.host_service.environments())
            if row.get("host_json"):
                self.host = hostsession.host_of(row, self.host_service.url)
                if self.no_truth:
                    self.host = blind(self.host)
        except Exception as exc:        # noqa: BLE001 - keep the host it had; the truth read after it says if that is wrong
            say(f"the host after the restart could not be read from the service: {type(exc).__name__}: {exc}")

    def _read_truth(self) -> list:
        """The simulator's truth now, [x, y, yaw], once: tried again for a few seconds while its port answers nothing (the restart has just settled)."""
        end = time.monotonic() + TRUTH_S
        while True:
            try:
                reader = outpost_host.truth_reader(self.host)
                try:
                    return [round(float(v), 4) for v in reader.read()[0]]
                finally:
                    reader.close()
            except (OSError, ValueError) as exc:
                if time.monotonic() > end:
                    raise RuntimeError(f"the truth cannot be read after the restart: {exc}") from None
                time.sleep(0.3)

    def _adopt_scene(self, scene: "scenefile.Scene") -> None:
        """The runner's scene (the truth guard's drops, the evaluator's record, the label of the runs) becomes the one the simulator now stands in."""
        self.scene, self.scene_id = scene, scene.id
        self.evaluator_scene = scenefile.describe(scene.path)
        scenefile.provide(scene, self.data)

    def _free_box_refusal(self, p: dict) -> dict | None:
        """RFC-0038 D19: a goal that would plan on the free box (scenemode.plans_on_free_box) on a host that simulates the scene, where the scene
        holds a hazard its robot cannot sense. What the robot senses is its navigator's word, asked now (the profile version may have changed
        since `hello` at start). A real host has no scene the runner knows: its `--scene` is the runs' label."""
        if not self.has_truth:
            return None
        declares = robots.declares_map(self.variant, self.robot_name)
        if not scenemode.plans_on_free_box(p, declares):
            return None
        return scenemode.free_box_refusal(p, self.scene, declares, self.api("hello").get("senses"), self.robot_name)

    def _calibrate(self, method: str, p: dict) -> dict:
        """The navigator's calibration methods, with the truth put in (contract 1.3): `calibration.status` of a procedure that is done
        adds `reference`, the distance the host's truth says the robot went between its marks, or null when this host has no truth (a real
        robot's: the operator's tape is the reference then). The navigator never sees it."""
        reply = self.api(method, p)
        if method == "calibration.start" and isinstance(reply, dict) and reply.get("ok"):
            self._calibration_stop()
            self.check = None
            if self.has_truth:
                self.calibration = CalibrationWatch(self.host)
        elif method == "calibration.status" and isinstance(reply, dict) and reply.get("state") in CALIBRATION_ENDS:
            if reply["state"] == "done":
                marks = reply.get("marks") or []
                if reply.get("procedure") in SELF_MEASURED:
                    self.check = self.check or (self.calibration.check_of(marks) if self.calibration else None)
                    reply = {**reply, **({"check": self.check} if self.check else {})}
                else:
                    reply = {**reply, "reference": self.calibration.reference_of(marks) if self.calibration else None}
            self._calibration_stop()
        return reply

    def _calibration_stop(self) -> None:
        if self.calibration is not None:
            self.calibration.stop()

    def _merge(self, route: dict) -> None:
        self.route["checks"] += route["checks"]
        if route["max"] is not None:
            self.route["max"] = max(self.route["max"] or 0, route["max"])

    def close(self) -> None:
        self._calibration_stop()
        if self.goal is not None and not self.goal._done.is_set():
            # a goal still running: cancelled, so the navigator stops the robot and gives the lease back before it ends
            try:
                self.api("goal.cancel")
                end = time.monotonic() + 15.0
                while time.monotonic() < end and not self.goal._done.wait(0.2):
                    pass
            except Exception:           # noqa: BLE001 - the navigator API already gone: the gate stops the robot
                pass
        if self.goal is not None:
            self.goal.finish()
            self._merge(self.goal.route)
        self._stop_navigator()
        if self.camera:
            self.camera.stop()
        self.log.close()
        try:
            self.dir.rmdir()
        except OSError:
            pass


class Handler(socketserver.StreamRequestHandler):
    def handle(self) -> None:
        for line in self.rfile:
            reply = jsonrpc.answer(line, getattr(self.server, "call", None) or self.server.runner.call)      # Server's, behind the token
            try:
                self.wfile.write((json.dumps(reply) + "\n").encode())
                self.wfile.flush()
            except OSError:
                return


class Server(socketserver.ThreadingTCPServer):
    allow_reuse_address = True
    daemon_threads = True

    def __init__(self, addr, runner: NavRunner, token: str | None = None):
        """Bound beyond loopback (ADR-0040 decision 11) a request must carry `params.token`; on loopback the API is open and a token is not asked for."""
        self.token = listen_token(addr[0], token)
        super().__init__(addr, Handler)
        self.runner = runner

    def call(self, method: str, params: dict):
        """The runner's `call`, behind the token when there is one. A caller opens one connection per call, so the token is the request's (`params.token`); the
        runner, and the navigator behind it, never see it."""
        given = params.pop("token", None) if isinstance(params, dict) else None
        if self.token and not (isinstance(given, str) and hmac.compare_digest(given.encode(), self.token.encode())):
            raise Unauthorized(f"this referee is reachable beyond loopback: every request carries params.token (${TOKEN_ENV})")
        return self.runner.call(method, params)


TOKEN_ENV = "OUTPOST_HOST_TOKEN"        # the host service's name for its token: the referee it starts is given it in its environment, never as an argument


class Unauthorized(Exception):
    """A request with no token, or the wrong one, on a referee bound beyond loopback."""

    def to_rpc(self) -> dict:
        return {"code": jsonrpc.REFUSED, "message": str(self), "data": {"code": "unauthorized"}}


def listen_token(host: str, token: str | None) -> str | None:
    """The token a referee listening on `host` asks for: none on loopback; beyond it `token` or $OUTPOST_HOST_TOKEN, and a ValueError when there is none (it does
    not start: the API moves a robot and has no other login)."""
    if is_loopback(host or "0.0.0.0"):
        return None
    token = token or os.environ.get(TOKEN_ENV) or None
    if not token:
        raise ValueError(f"outpost-runner referee is to listen on {host or 'every interface'}, beyond loopback: set ${TOKEN_ENV} (each request carries it) or listen on 127.0.0.1")
    return token


def blind(host):
    """The same simulator host with no truth port: a runner on it has no sampler, no truth guardrails and no camera, as on a real robot."""
    import dataclasses
    if not outpost_host.has_truth(host):
        return host         # a real robot's host (and one already blind) has none to leave out
    if host.kind != "pollen-duck-sim":
        raise ValueError(f"--no-truth is for a host whose truth is optional (pollen-duck-sim), not {host.kind!r}")
    return dataclasses.replace(host, truth_port=None)


def referee_host(service_url: str | None, wait_s: float = 60.0):
    """The simulator host this referee runs against: what the host service describes in /environments for this robot (`host_json`, ADR-0040 amendment 1: no host
    file). `service_url` is the service that started this referee (`--host-service`); a referee started by hand reads the installation's entry for the robot, else
    the default service. The service gives its row as soon as the simulator is up, before the referee it is starting answers."""
    from outpost_runner import hostsession
    from outpost_runner.placement import HostService, Refused
    name = robots.get().NAME
    service_url = service_url or hostsession.service_url(name)
    svc, end = HostService(service_url), time.monotonic() + wait_s
    while True:
        try:
            row = hostsession.pick(name, None, svc.environments())
            if row.get("host_json"):
                return hostsession.host_of(row, service_url)
        except Refused as exc:
            if time.monotonic() > end:
                sys.exit(f"outpost-runner referee: the host service at {service_url} gave no host for {name}: {exc}")
        if time.monotonic() > end:
            sys.exit(f"outpost-runner referee: the host service at {service_url} has no running simulator for {name} after {wait_s:g} s")
        time.sleep(0.5)


def served_by_service(service_url: str | None, version: int | None = None) -> tuple:
    """What the host service itself serves for this robot (VIEWER-PLATFORM-PLAN step 4), from its /environments row: the camera's face socket (None for every robot with no
    reader: the referee then serves the camera) its sensor reader's routes (the navigator's connections to them are counted) and its control address (where the referee records for a goal; None with no reader). A service that cannot be asked gives none, as the host above would have failed."""
    from outpost_runner import hostsession
    from outpost_runner.placement import HostService, Refused
    try:
        url = service_url or hostsession.service_url(robots.get().NAME)
        row = hostsession.pick(robots.get().NAME, None, HostService(url).environments())
    except (Refused, OSError):
        return None, (), None
    why = hostsession.version_mismatch(row, version)
    if why:
        sys.exit(f"outpost-runner referee: {why}")
    return hostsession.face_of(row), hostsession.reader_routes(row), hostsession.reader_control(row)


def perception_served(service_url: str | None) -> dict | None:
    """The robot's perception process's row from the host service's /environments (RFC-0053 3.3, its own key), `{socket, control, recordings_dir, pid, ...}` or the failed one; None for a
    robot with none or a service that cannot be asked (no reader to refuse a goal for then). Kept apart from `served_by_service`, whose three values other callers unpack."""
    from outpost_runner.placement import HostService, Refused
    try:
        url = service_url or hostsession.service_url(robots.get().NAME)
        return hostsession.perception_of(hostsession.pick(robots.get().NAME, None, HostService(url).environments()))
    except (Refused, OSError):
        return None


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--bind", default="127.0.0.1:8061", help="host:port (loopback by default, open; beyond loopback it needs $OUTPOST_HOST_TOKEN and each request carries it)")
    ap.add_argument("--gate", type=Path, help="the robot's socket: a gate's (default: the installation's robots.<robot>.gate, where Mission Control reads it, "
                    "else the simulator's gate socket from the host service)")
    ap.add_argument("--rtf-low", type=float, default=RTF_LOW, help="the real-time factor under which a run has no verdict (the anomaly rtf_low); "
                    "a test raises it to prove the check on a simulator that is not slow")
    ap.add_argument("--no-truth", action="store_true", help="run as on a real robot: read no truth from the simulator host (a simulated duck, for the runner's "
                    "no-truth path; the host service passes it for an entry whose `referee` says `truth: false`)")
    ap.add_argument("--inputs", action="store_true", help="keep everything the navigator is told in inputs-<n>.jsonl under --out, for a playback (RFC-0067); off by default. The host service "
                    "passes it for an entry whose `referee` says `inputs: true`")
    ap.add_argument("--client", default="outpost-runner referee", help="the name the navigator takes the lease under")
    ap.add_argument("--host-service", help="the host service's URL (http://127.0.0.1:8050), which restarts the simulator at a start pose for runner.place: the host "
                    "service gives it when it starts this (ADR-0040 decision 11); without it a placement fails no_host_service")
    ap.add_argument("--data", type=Path, default=default_data(),
                    help="the Observatory's data folder: each goal run is written there as a run (env OBSERVATORY_DATA)")
    ap.add_argument("--out", type=Path, default=Path("state/nav"), help="the navigator's own output folders, one per goal run")
    ap.add_argument("--scene", required=True, help="the world of the runs (RFC-0048: no default): scenes/<id>/scene.json of the repository, or of --scene-root; "
                    "a real robot's is `unmapped`, the no-layout scene")
    ap.add_argument("--scene-root", type=Path, help="the folder whose <id>/scene.json is --scene (default: the repository's scenes): the host service writes a scene sent by "
                    "content there, named by its checksum")
    add_impairment_arg(ap)
    ap.add_argument("--robot", help="the robot, by its registered name (default: the only one registered)")
    robots.add_profile_version_arg(ap)
    args = ap.parse_args()
    robots.select(args.robot)
    version = robots.pin_profile_version(args.profile_version)      # before the navigator starts: it is handed the version's file, and each goal's evaluator reads the same one
    if args.data is None:
        sys.exit("outpost-runner referee: --data (or OBSERVATORY_DATA): where the runs are written")
    listen, _, port = args.bind.rpartition(":")
    try:
        token = listen_token(listen or "127.0.0.1", None)         # before anything starts: a refusal leaves no navigator behind
    except ValueError as exc:
        sys.exit(str(exc))
    host = referee_host(args.host_service)
    face, readers, reader = served_by_service(args.host_service, version)
    runner = NavRunner(host, args.data, args.out, args.scene, args.client, args.gate, args.rtf_low, args.depth_impairment,
                       args.host_service, args.no_truth, args.scene_root, face, readers, reader, perception_served(args.host_service), args.inputs)
    srv = Server((listen or "127.0.0.1", int(port)), runner, token)
    runner.listen_port = srv.server_address[1]
    signal.signal(signal.SIGTERM, lambda *_: sys.exit(0))      # a terminate stops the navigator API too (runner.close)
    say(f"{args.bind}, the navigator API pid {runner.proc.pid}, robot "
        f"{runner.robot_socket}, camera {runner.camera_path if runner.camera_path else 'none (no truth)'}{' (the host service serves it)' if runner.face else ''}, runs in {args.data}")
    lag.watch("outpost-runner referee", say=lambda line: print(line, flush=True))
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        runner.close()


if __name__ == "__main__":
    main()
