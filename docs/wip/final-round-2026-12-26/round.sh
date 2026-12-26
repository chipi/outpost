#!/usr/bin/env bash
# The final round in two parts on one OUT: criteria 1-3's sets plus the flaky scenes outside them at repeats 1-3, then the whole flaky set at repeats 4-6.
set -u
OUT=/home/marko/.cache/rls/finalround/out
C1="25:2 26:1 26:2 26:3 26:4 26:5 26:6 26:7 26:8 27:1 27:2 27:3 27:4 27:5 27:6 27:7 27:8"
SEALED=$(for c in 29 30 31; do for s in 401 402 403 404 405 406 407 408; do printf '%s:%s ' $c $s; done; done)
V1=$(for c in 1 2 3 4 14 15; do for s in 1 2 3 4 5; do printf '%s:%s ' $c $s; done; done)
FLAKY_OUT="29:308 30:301 30:302 30:303 30:305 30:306 30:308"
FLAKY="25:2 26:1 26:3 26:6 27:4 $FLAKY_OUT"
SCENES="$C1 $SEALED $V1 $FLAKY_OUT" bash /home/marko/.cache/rls/finalround/lab.sh "$OUT" 1 3 || exit $?
SCENES="$FLAKY" bash /home/marko/.cache/rls/finalround/lab.sh "$OUT" 4 6
