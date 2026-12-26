# camera_ai fixtures

`runner-rehearsal.json` is the `runner.json` of a rehearsal run on 2026-12-26 (ev3-base-oak,
apartment-objects, the free pixel-oracle stand-in, not a paid model). It is trimmed to the keys the
camera AI reading uses: `key`, `state`, `truth_connections`, `build` (its id fields),
`perception_part`, `perception_connections` and the whole `perception_check`. Nothing else was
changed.

It shows the old label problem as it was: the run said `remote: "live"` although a stand-in
answered (the rehearsal's own `STAND-IN.txt` says so). Its answers carry no `truth_pose_by`, so the
reading cannot call it a real AI model. The other records the test needs (unscored, off, damaged,
stand-in) are made from it in the test.
