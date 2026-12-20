# Renaming the repository and the site to outpost: the plan

**Status:** steps 1 and 2 done 2026-12-20 (the operator confirmed the site's address may change):
`chipi/outpost` on GitHub, the site, the links and ADR-0041 amendment 1. Steps 3 to 6 not done. The
operator decided the rename on 2026-12-19 (the decision
survey, `mvp-name` option b: "Rename repo and site to outpost"), which goes past ADR-0041 decision 1
("the repository's name and the docs site's address are not changed by this ADR"). Counted on
origin/main 3157f602: 169 files name `robotics-lab`, about 380 mentions in `docs/` and `README.md`.
`chipi/outpost` does not exist on GitHub (`gh api repos/chipi/outpost`: 404), so the name is free.

The rename has three kinds of name in it, and each kind has a different owner and risk.

## 1. The repository and the site (mine, with one confirmation)

| Step | What | Risk |
| --- | --- | --- |
| 1.1 | Rename `chipi/robotics-lab` to `chipi/outpost` on GitHub (`gh repo rename`) | GitHub redirects the old repository URL, `git clone`, `fetch` and `push`; the redirect breaks if a repository named `robotics-lab` is created again |
| 1.2 | `mkdocs.yml`: `site_name`, `site_url` (`https://chipi.github.io/outpost/`), `repo_name`, `repo_url` | **GitHub Pages does not redirect a project site:** every link to `chipi.github.io/outpost/...` breaks the moment the site is rebuilt under the new name |
| 1.3 | The links in code and docs to `github.com/chipi/outpost` and `chipi.github.io/outpost` (`apps/workshop/src/outpost_workshop/api.py` `REPO_URL` and its RFC link, `test_desk.py`, the CONTRACT files, README, guides, ADRs and RFCs) | none beyond 1.2; `docs/history` keeps its old text, as dated records do |
| 1.4 | `git remote set-url origin` in each checkout and worktree on this machine | none: the redirect covers a checkout that is not updated |
| 1.5 | The other repositories that cite the URL (robotics-evals, microduck-nav, the homelab): their links | the redirect covers the repository links; their links to the site break as in 1.2 |

**To confirm before 1.1:** the old site address stops working (1.2). If links to it matter (a post,
a bookmark, another repository), the alternative is to keep the repository's name and change only
the site's title, or to add a page under the new site that lists the old paths. I recommend the
rename as decided, with a grep of the other three repositories for `chipi.github.io/outpost`
first.

## 2. Names the running system uses (each one a change to shared state)

These are not the repository's name: they are identities that running programs, other machines or
stored data match on. ADR-0041 decision 1 says a name that must be unique on a machine is outpost's,
so each should change, but none can change by a rename of text alone.

| Name | Where | What matches on it | How to change it |
| --- | --- | --- | --- |
| `robotics-lab-sim.lock` | `libs/simhost/src/outpost_host/lock.py:42`, the sim-run skill | **every checkout that runs a simulator**: the operator's live host service runs from `/work/robotics-lab/main`, which is behind main | change only when every running checkout reads the new path; a checkout on the old path and one on the new would start two simulators at once. Safest: the new name in code with the old one still taken as well for one release, or `OUTPOST_SIM_LOCK` set in the installation for both |
| `robotics-lab-gate` | `libs/runner/src/outpost_runner/gate.py:47`, `apps/mission-control/src/mission_control/duck.py:32` | robotd shows it as `move.source`; Mission Control tells its own moves from others' by it | both in one commit, with the test that pins it; the real duck's robotd sees the new name |
| `robotics-lab-<service>`, namespace `robotics-lab` | `libs/runfile/src/runfile/telemetry.py:132` | Grafana dashboards, VictoriaMetrics series, GlitchTip | the series' history keeps the old name: the dashboards query both, or the history is accepted as split at the rename date |
| dashboard uid and folder `robotics-lab-live`, `robotics-lab` | `dashboards/robotics-lab-live.json`, `scripts/grafana_import.py` | the homelab's Grafana | import under the new uid, delete the old one (the operator's go) |
| compose project `robotics-lab` | `compose.yml:10`, `Makefile` `stack-down` | the X3's containers and their volumes | renaming the project recreates the stack under a new name; with a rollback and the operator's go, at the staging cut-over (one change instead of two) |
| `~/.cache/robotics-lab-tests`, `robotics-lab-nightly` | the Makefile, the page tests, `nightly-sim.sh` | nothing outside the machine | free to change |

**Recommendation:** the free names with the gate's name, in a pass of their own. The gate's name
cannot change in one commit alone: the deployed Mission Control (the X3) and the operator's host
service run older code, and a gate with a new name beside a Mission Control that knows only the old
one would read its own moves as another's. So Mission Control first takes both names as its own, and
the gate's name changes once every running copy has that. The telemetry names and the
dashboard together, the operator choosing between querying both and a split history. The compose
project when the stack moves to the operator's new hardware (the staging cut-over was withdrawn
2026-12-20). The lock file last, after the operator's host service runs main.

## 3. The folders on the machines (the operator's)

`/work/robotics-lab` on this machine and `/srv/robotics-lab` on the X3 hold the live checkouts, the
data, the index, the deploy state and the systemd units' paths. Moving them is a migration like
ADR-0043's (`docs/guides/migrate-the-layout.md`), run by the operator after that one, with the
services stopped, the folder moved, the installation file and the units rewritten
(`scripts/nightly/render_units.py`), and a rollback. Nothing in the code names these folders since
ADR-0043 (the layout module derives them), except dated records and test fixtures.

## Order

1. ADR-0041 amended with the decision of 2026-12-19 (the repository and the site are renamed): done.
2. Section 1, after the operator confirms the site's address may change: done 2026-12-20.
3. Section 2's free names; the gate's name in two releases (Mission Control takes both, then the
   gate changes). The first release is built (2026-12-20): Mission Control reads `outpost-gate` as
   its own beside `robotics-lab-gate` (`duck.py` `GATE_UPSTREAM_NEXT`); the gate changes once the
   deployed Mission Control and the operator's host service run it.
4. The telemetry names and the dashboard. **Built 2026-12-20:** `outpost-<service>`, namespace
   `outpost`, metrics `outpost.*`, dashboard `outpost-live` in folder `outpost`; the operator chose
   no bridge for the history. The deployed stack sends the new names (main deployed 2026-12-20).
   Not yet: the dashboard imported (the Grafana folder `outpost` waits on the homelab), the old
   one deleted.
5. The compose project, when the stack moves to the new hardware.
6. The folders (section 3), the operator's migration; then the lock file.
