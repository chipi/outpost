"""outpost-runner SUBCOMMAND [ARGS]: the runner's one command (ADR-0041 decision 4). Each subcommand is the module that was a command of
its own (`lab-challenge` and the others); its flags are its own, and `--robot R --env E` mean what they mean everywhere.

    referee        the navigator server in front of one robot's navigator (RFC-0022)
    face           the simulated camera's seam 7 as a program the host service starts (VIEWER-PLATFORM-PLAN step 4)
    image-face     the simulated depth camera's `camera.image` (RFC-0053 4.3) as a program the host service starts, for a robot with a kit (RFC-0039's revision of 2026-12-25, R5)
    challenge, explore, go, eval, rooms, scenarios, score-sheet, link, model
    profile candidate   a candidate version of a robot's profile in the store, naming a model and its options (RFC-0044 step 6b)
    playback RUN --position   a recorded drive's position found again by this code, without driving (RFC-0067)
    project scores RUNS   finished drives entered as one score of a training project in the Workshop (RFC-0059); prints first, writes with --send
    evaluation run | compare   a dataset played on a private host service, and two evaluations compared (RFC-0045)
    measure cpu | range | walk
    bench run   a bench file in a simulator, written as a run (RFC-0042 W1b)
"""

import importlib
import sys

# subcommand -> (module, what the module's main() takes)
COMMANDS = {
    ("referee",): "outpost_runner.navapi",
    ("face",): "outpost_runner.face",
    ("image-face",): "outpost_runner.image_face",
    ("challenge",): "outpost_runner.challenge",
    ("evaluation", "run"): "outpost_runner.evaluation_run",
    ("evaluation", "compare"): "outpost_runner.evaluation_compare",
    ("explore",): "outpost_runner.explore_run",
    ("go",): "outpost_runner.go",
    ("eval",): "outpost_runner.evaluate",
    ("rooms",): "outpost_runner.rooms",
    ("scenarios",): "outpost_runner.scenarios",
    ("score-sheet",): "outpost_runner.measure_score",
    ("link",): "outpost_runner.link",
    ("model",): "outpost_runner.model",
    ("playback",): "outpost_runner.playback",
    ("project", "scores"): "outpost_runner.project_scores",
    ("profile",): "outpost_runner.profile_cmd",
    ("bench", "run"): "outpost_runner.bench_run",
    ("measure", "cpu"): "outpost_runner.measure_cpu",
    ("measure", "range"): "outpost_runner.measure_range",
    ("measure", "walk"): "outpost_runner.measure_walk",
}


def usage() -> str:
    names = [" ".join(k) for k in COMMANDS]
    return "usage: outpost-runner SUBCOMMAND [ARGS]\nsubcommands: " + ", ".join(names)


def main(argv=None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    for key in sorted(COMMANDS, key=len, reverse=True):
        if tuple(argv[:len(key)]) == key:
            sys.argv = ["outpost-runner " + " ".join(key), *argv[len(key):]]
            code = importlib.import_module(COMMANDS[key]).main()
            return code if isinstance(code, int) else 0
    print(usage(), file=sys.stderr)
    return 0 if argv[:1] in (["-h"], ["--help"]) else 2


if __name__ == "__main__":
    sys.exit(main())
