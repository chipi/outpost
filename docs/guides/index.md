# User guides

Provisional guides for using the lab, written 2026-11-26 against main and run against the fake
robot, a fixture run and the simulated brick. Each starts with what the app is for, its key use
cases and the few words it uses, then walks through the basic steps with a screenshot each, and
ends with what it does not cover yet.

| Guide | For |
| --- | --- |
| [Mission Control](mission-control.md) | Operating robots: readiness, sites and areas, goals, watching a run, STOP |
| [The Observatory](observatory.md) | Watching and replaying every run: the 3D scene, belief against truth, the timeline, alarms |
| [The NXT web app](nxt-web.md) | Driving and debugging the NXT directly; the brick's gate that Mission Control drives through |
| [The lab from the command line](command-line.md) | The simulator, one run, the challenge course, scenario sets, training, the checks, the sensor reader and the Workshop |
| [Compare two versions of the position code](compare-position-code.md) | Which version knows better where the robot is, from recorded drives, before driving again |
| [Bring your own sensor](bring-your-own-sensor.md) | A sensor page, a driver and a unit for the Workshop: what each is and how it is checked |
| [Set up a machine](set-up-a-machine.md) | A development or a production host from a bare Ubuntu: packages, environments, meshes, Pollen's simulator, the host service, the deploy, the check |
| [How we train](how-we-train.md) | Start here for any training: the one way it runs, the steps, which machine, what a recipe must do |
| [Train on this machine as another user](train-as-another-user.md) | The user made for training, its sudoers rule, the check and the undo; what it does not close |
| [Train somewhere else](train-by-hand.md) | A job for any trainer you carry a bundle to, and the result's import: `outpost-learn`, `outpost-runner model import --bundle` |

Start with Mission Control and the Observatory: a run started in one is watched in the other.

**Retaking the screenshots:** `make screenshots-guides` (Mission Control and the Observatory) and
`make screenshots-gate`. They need no simulator; the Body and Explorer shots need the robot meshes
(`make robots`: the meshes are not in git; it builds them from Pollen's checkout,
else from the pinned model it fetches, so a fresh worktree has them too).
