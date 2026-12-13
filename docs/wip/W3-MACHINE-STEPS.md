# W3: this machine's steps (the operator's duck simulator onto the host service)

**Status:** written 2026-12-13 for the coordinator to apply after W3's report. Nothing here was
applied by the implementer: `~/.config/outpost/installation.json` and `host.json` are the
operator's, untouched. A copy of both is in `~/.config/outpost/backup-2026-12-13-before-W3/`.

## What changes

The duck's simulator no longer comes from `~/.config/outpost/host.json`. It comes from the
installation: an `environments` entry for the duck in `pollen` (where the host service is) and
`simulators.pollen` (Pollen's two checkouts). The host service, `outpost-host serve`, reads both and
keeps duck-sim's state under the installation's `state`, in
`~/.local/state/outpost/host/duck-pollen/sim/`, not in `~/.cache/duck-sim/`, and on a free body
server port, not 7801. Derived from the current `host.json`:

| `host.json` | Installation |
| --- | --- |
| `pollen.microduck`, `pollen.microduck_rl` | `simulators.pollen.microduck`, `.microduck_rl` |
| `cargo_bin` | `simulators.pollen.cargo_bin` |
| `robot: duck-a` | duck-sim's own name for it; the service uses it |
| `state: ~/.cache/duck-sim` | `<installation.state>/host/duck-pollen/sim` |
| `truth_port: 7801` | a free port picked at `up`; read from `outpost-host environments` |

## The two blocks to add

The entry. No `scene`: duck-sim's own default, as today. `spawn` is the duck's dock, the origin of
Pollen's scene. No `takeover`: nobody may take the control lock, as in the host file (add the
laptop's client name to `takeover` if it should).

```json
"environments": [
  {"robot": "duck", "environment": "pollen", "host": "http://127.0.0.1:8050",
   "spawn": [0.0, 0.0, 0.0]}
]
```

The simulator's settings:

```json
"simulators": {
  "pollen": {"microduck": "/work/pollen/microduck",
             "microduck_rl": "/work/pollen/microduck_rl",
             "cargo_bin": "~/.cargo/bin"}
}
```

`robots.duck` (`navigator`, `gate`, `registration`) stays as it is: the keys are for a robot with
no entries and are not read once the entry exists, so this step only adds. Remove them later.

**The deployed stack reads this file too.** Mission Control on the X3 (the container) lists the
duck's environments from the host service at the entry's `host` once the entry exists. With no
service running on 8050 the duck shows no environment there until `outpost-host serve` is started.
Say so to the operator before applying.

## The one command to apply

Adds both blocks, keeps a dated copy beside the file, and leaves everything else as it is
(`jq` is installed at `/usr/bin/jq`):

```bash
f=~/.config/outpost/installation.json && cp "$f" "$f.bak-2026-12-13-W3" && jq '. + {
  environments: [{robot: "duck", environment: "pollen",
                  host: "http://127.0.0.1:8050", spawn: [0, 0, 0]}],
  simulators: {pollen: {microduck: "/work/pollen/microduck",
                        microduck_rl: "/work/pollen/microduck_rl",
                        cargo_bin: "~/.cargo/bin"}}}' "$f.bak-2026-12-13-W3" > "$f.new" \
  && mv "$f.new" "$f"
```

The command would replace an `environments` or `simulators` key the file already had; the
file has neither today (read 2026-12-13), so it only adds.

## Then, so the first `up` needs no network

The walking policy lives in `~/.cache/duck-sim/policies/` today; the service's duck-sim looks in
its own state folder. Copy it once, or the first `up` fetches it:

```bash
mkdir -p ~/.local/state/outpost/host/duck-pollen/sim \
  && cp -a ~/.cache/duck-sim/policies ~/.local/state/outpost/host/duck-pollen/sim/
```

## Check

```bash
.claude/skills/sim-run/scripts/preflight.py     # READY: the entry, simulators.pollen
scripts/host-check                              # reads the same installation
```

Both read `~/.config/outpost/installation.json` when `OUTPOST_INSTALLATION` is unset. Before the
command above they fail on "installation entry" and "simulators.pollen" (checked 2026-12-13).
Known and not caused by W3: `host-check` fails two lines about Pollen's checkouts, which carry
the odometry patch files beyond its allowed list, and the body server's older touches version.

## Retiring the host file

With the installation applied, the host file is read by nothing in the repository
(`grep -rn host.json` finds history only). When the operator says so, move it aside, the copy
in the backup folder stays:

```bash
mv ~/.config/outpost/host.json ~/.config/outpost/host.json.retired-2026-12-13
```

The old simulator state, `~/.cache/duck-sim/`, is not used by the service; it can stay or go with
the operator's own say. Nothing stopped or removed it.
