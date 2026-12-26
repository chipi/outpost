"""A tiny recipe for the trainer service (RFC-0057 step 5): standard library only, a few seconds on a CPU, and everything a result needs. It "trains" the two numbers of a line
(`action = scale * obs + offset`) by gradient descent on made-up data, and writes into `--out`:

    model_<N>.onnx        a real, valid ONNX model of that line (hand-encoded protobuf: Mul then Add, opset 13), N = the last checkpoint step
    model_<N>.onnx.json   its sidecar (task, obs_layout, policy_step_s, lateral_limit, robot, layer)
    curves.json           the loss at each step
    ckpt_<N>.pt           a checkpoint (here a few lines of JSON: the service stores it and never opens it)

On SIGTERM it saves the model and a checkpoint at once and exits 0, which is what a long recipe should do when the service stops it. It is a stand-in for a real training: it learns
nothing about a robot, and its model is not one to run on one.

    python train.py --out out [--seed 1] [--steps 300] [--ckpt-every 100] [--slow]
"""

import argparse
import json
import os
import random
import signal
import struct
import sys
import time

TASK, OBS_LAYOUT, ROBOT, LAYER = "Example-Line", "nav-1343-v1", "duck", "local_controller"
WIDTH = 1343        # the observation vector's length, nav-1343-v1


# -- ONNX, by hand: protobuf is varints and length-delimited fields; this is the whole of what a Mul-then-Add model needs ----------------------------------------------------------

def varint(n: int) -> bytes:
    out = bytearray()
    while True:
        b = n & 0x7F
        n >>= 7
        out.append(b | (0x80 if n else 0))
        if not n:
            return bytes(out)


def field(number: int, wire: int, payload: bytes) -> bytes:
    return varint(number << 3 | wire) + payload


def text(number: int, s: str) -> bytes:
    raw = s.encode()
    return field(number, 2, varint(len(raw)) + raw)


def blob(number: int, raw: bytes) -> bytes:
    return field(number, 2, varint(len(raw)) + raw)


def number(n: int, value: int) -> bytes:
    return field(n, 0, varint(value))


def value_info(name: str, width: int) -> bytes:
    dims = blob(1, number(1, 1)) + blob(1, number(1, width))                       # shape [1, width]
    tensor = number(1, 1) + blob(2, dims)                                           # elem_type FLOAT, shape
    return text(1, name) + blob(2, blob(1, tensor))                                 # name, type.tensor_type


def initializer(name: str, value: float) -> bytes:
    return number(1, 1) + number(2, 1) + text(8, name) + blob(9, struct.pack("<f", value))      # dims [1], FLOAT, name, raw_data


def node(op: str, inputs: list, output: str, name: str) -> bytes:
    return b"".join(text(1, i) for i in inputs) + text(2, output) + text(3, name) + text(4, op)


def onnx_line(scale: float, offset: float) -> bytes:
    graph = (blob(1, node("Mul", ["obs", "scale"], "scaled", "mul")) + blob(1, node("Add", ["scaled", "offset"], "action", "add")) + text(2, "line")
             + blob(5, initializer("scale", scale)) + blob(5, initializer("offset", offset)) + blob(11, value_info("obs", WIDTH)) + blob(12, value_info("action", WIDTH)))
    return number(1, 8) + text(2, "outpost-train-example") + blob(7, graph) + blob(8, number(2, 13))     # ir_version 8, the graph, opset 13


# -- the "training" -----------------------------------------------------------------------------------------------------------------------------------------------------------

def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--out", required=True)
    ap.add_argument("--seed", type=int, default=1)
    ap.add_argument("--steps", type=int, default=300)
    ap.add_argument("--ckpt-every", type=int, default=100)
    ap.add_argument("--slow", action="store_true", help="a pause at each step, so a stop can be tried")
    a = ap.parse_args(argv)
    os.makedirs(a.out, exist_ok=True)
    rng = random.Random(a.seed)
    true_scale, true_offset = 2.0, 1.0
    data = [(x, true_scale * x + true_offset + rng.gauss(0, 0.05)) for x in (rng.uniform(-1, 1) for _ in range(64))]
    scale, offset, lr, losses = 0.0, 0.0, 0.1, []
    stop = []
    signal.signal(signal.SIGTERM, lambda *_: stop.append(True))

    def save(step: int) -> None:
        model = f"model_{step}.onnx"
        with open(os.path.join(a.out, model), "wb") as f:
            f.write(onnx_line(scale, offset))
        with open(os.path.join(a.out, model + ".json"), "w") as f:
            json.dump({"task": TASK, "obs_layout": OBS_LAYOUT, "policy_step_s": 0.02, "lateral_limit": 0.12, "robot": ROBOT, "layer": LAYER}, f)
        with open(os.path.join(a.out, "curves.json"), "w") as f:
            json.dump({"loss": losses, "step": list(range(1, len(losses) + 1))}, f)
        with open(os.path.join(a.out, f"ckpt_{step}.pt"), "w") as f:
            json.dump({"step": step, "scale": scale, "offset": offset, "seed": a.seed}, f)

    print(f"training a line on {len(data)} points for {a.steps} steps (seed {a.seed})", flush=True)
    step = 0
    while step < a.steps and not stop:
        step += 1
        gs = go = loss = 0.0
        for x, y in data:
            err = scale * x + offset - y
            loss += err * err
            gs += 2 * err * x
            go += 2 * err
        scale -= lr * gs / len(data)
        offset -= lr * go / len(data)
        losses.append(loss / len(data))
        if a.slow:
            time.sleep(0.2)
        else:
            time.sleep(0.004)        # a few seconds in all: long enough to be stopped, short enough to wait for
        if step % a.ckpt_every == 0 and step < a.steps:
            save(step)
            print(f"step {step}: loss {losses[-1]:.5f} (checkpoint saved)", flush=True)
    if stop:
        print(f"SIGTERM at step {step}: saving the model and a checkpoint, then stopping", flush=True)
    save(step)
    print(f"done at step {step}: scale {scale:.3f} offset {offset:.3f} loss {losses[-1]:.5f}", flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
