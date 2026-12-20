"""Step 4: arrange the trained weights for a hardware grid of any size.

Run:     python make_grid.py                      (8 rows x 8 columns)
         python make_grid.py --rows 16 --cols 8
Reads:   ../build/*.mem from quantize.py
Writes:  ../fpga/rtl/tpu_config.sv, ../fpga/grid_*.mem, ../fpga/expect_*.mem
         (it replaces the old copies of these files)

Rows = neurons worked on at once. Columns = inputs read at once.
Run it again after every new training run or change of grid size, then
recompile in Quartus.
"""
import argparse
import math

import numpy as np

from tpu_model import (BUILD, HIDDEN, INPUTS, LANES, LAYER2_BASE, OUTPUTS,
                       TpuModel, read_mem)

FPGA = BUILD.parent / "fpga"
SIZES = [1, 2, 4, 8, 16]        # must divide both 784 and 32


def write_wide(name, rows):
    """Each row of bytes becomes one hex line, first byte in the lowest bits."""
    rows = np.asarray(rows).astype(np.int64) & 0xFF
    lines = ["".join(f"{b:02x}" for b in row[::-1]) for row in rows]
    (FPGA / name).write_text("\n".join(lines) + "\n")


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--rows", type=int, choices=SIZES, default=8)
    p.add_argument("--cols", type=int, choices=SIZES, default=8)
    a = p.parse_args()
    R, C = a.rows, a.cols

    # Undo the 4-neuron packing: back to one row of weights per neuron.
    tpu = TpuModel()
    w1 = np.stack([tpu.weights[n // LANES * INPUTS:][:INPUTS, n % LANES]
                   for n in range(HIDDEN)])
    w2 = np.stack([tpu.weights[LAYER2_BASE + n // LANES * HIDDEN:]
                   [:HIDDEN, n % LANES] for n in range(OUTPUTS)])
    b1, b2 = tpu.biases[:HIDDEN], tpu.biases[HIDDEN:HIDDEN + OUTPUTS]

    g1, g2 = HIDDEN // R, math.ceil(OUTPUTS / R)
    s1, s2 = INPUTS // C, HIDDEN // C
    spare = g2 * R - OUTPUTS            # unused rows in the last group
    w2 = np.pad(w2, ((0, spare), (0, 0)))
    biases = np.concatenate([b1, np.pad(b2, (0, spare))])

    words = [w[g * R:(g + 1) * R, s * C:(s + 1) * C].reshape(-1)
             for w, groups, steps in ((w1, g1, s1), (w2, g2, s2))
             for g in range(groups) for s in range(steps)]
    write_wide("grid_weights.mem", words)
    (FPGA / "grid_biases.mem").write_text(
        "\n".join(f"{int(b) & 0xFFFFFFFF:08x}" for b in biases) + "\n")

    images = read_mem(BUILD / "test_images.mem", np.int32)
    tests = len(images) // INPUTS
    write_wide("grid_images.mem", images.reshape(-1, C))
    for new, old in (("grid_labels", "test_labels"),
                     ("expect_hidden", "test_hidden"),
                     ("expect_scores", "test_scores"),
                     ("expect_digits", "test_digits")):
        (FPGA / f"{new}.mem").write_text((BUILD / f"{old}.mem").read_text())

    depth = len(words)
    (FPGA / "rtl" / "tpu_config.sv").write_text(f"""\
// Written by make_grid.py. Don't edit: run the script again instead.
package tpu_config;
    localparam int ROWS      = {R};      // neurons worked on at once
    localparam int COLS      = {C};      // inputs read at once
    localparam int SHIFT     = {tpu.shift};     // from training
    localparam int HIDDEN    = {HIDDEN};
    localparam int GROUPS1   = {g1};     // layer 1: groups of neurons
    localparam int STEPS1    = {s1};     // layer 1: steps per group
    localparam int GROUPS2   = {g2};
    localparam int STEPS2    = {s2};
    localparam int SCORES    = GROUPS2 * ROWS;
    localparam int BIASES    = HIDDEN + SCORES;
    localparam int TESTS     = {tests};
    localparam int WGT_DEPTH = {depth};
    localparam int WGT_AW    = $clog2(WGT_DEPTH);
    localparam int IMG_AW    = $clog2(STEPS1);
    localparam int TEST_AW   = $clog2(TESTS * STEPS1);
    localparam int GROUP_W   = 6;
endpackage
""")
    print(f"Grid: {R} rows x {C} columns = {R * C} multipliers")
    print(f"Weight memory: {depth} words of {R * C * 8} bits")
    print("Files saved in", FPGA)


if __name__ == "__main__":
    main()
