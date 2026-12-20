"""Whole-number model of the FPGA. The hardware must match this bit for bit.

It reads the same .mem files as the FPGA and works in the same order:
4 neurons at a time, one input per clock cycle.

weights.mem  one 32-bit word per line = 4 signed bytes.
             Byte 0 (lowest) is for the 1st neuron of the group, byte 3 the 4th.
             Layer 1: address = group*784 + pixel         (8 groups)
             Layer 2: address = 6272 + group*32 + input   (3 groups)
biases.mem   signed 32-bit, 32 for layer 1 then 12 for layer 2
             (10 real ones, plus 2 zeros to fill the last group)
shift.mem    how far to shift layer 1 results right
"""
from pathlib import Path

import numpy as np

BUILD = Path(__file__).resolve().parent.parent / "build"
INPUTS, HIDDEN, OUTPUTS, LANES = 784, 32, 10, 4
GROUPS1 = HIDDEN // LANES                       # 8
GROUPS2 = (OUTPUTS + LANES - 1) // LANES        # 3
LAYER2_BASE = GROUPS1 * INPUTS                  # 6272


def read_mem(path, dtype):
    return np.array([int(line, 16) for line in path.read_text().split()],
                    dtype=np.uint32).astype(dtype)


class TpuModel:
    def __init__(self, folder=BUILD):
        words = read_mem(folder / "weights.mem", np.uint32)
        # Split each word into its 4 signed bytes: shape (address, lane)
        self.weights = np.stack(
            [((words >> (8 * k)) & 0xFF).astype(np.uint8).view(np.int8)
             for k in range(LANES)], axis=1).astype(np.int64)
        self.biases = read_mem(folder / "biases.mem", np.int32).astype(np.int64)
        self.shift = int((folder / "shift.mem").read_text(), 16)

    def run(self, image):
        """image: 784 whole numbers, 0..127. Returns (digit, scores, hidden)."""
        image = np.asarray(image, dtype=np.int64).reshape(INPUTS)

        hidden = np.zeros(HIDDEN, dtype=np.int64)
        for g in range(GROUPS1):
            w = self.weights[g * INPUTS:(g + 1) * INPUTS]
            lanes = slice(g * LANES, (g + 1) * LANES)
            total = self.biases[lanes] + image @ w
            # ReLU, shift right, then cap at 127
            hidden[lanes] = np.minimum(np.maximum(total, 0) >> self.shift, 127)

        scores = np.zeros(GROUPS2 * LANES, dtype=np.int64)
        for g in range(GROUPS2):
            start = LAYER2_BASE + g * HIDDEN
            lanes = slice(g * LANES, (g + 1) * LANES)
            scores[lanes] = (self.biases[HIDDEN:][lanes]
                             + hidden @ self.weights[start:start + HIDDEN])
        scores = scores[:OUTPUTS]
        # On a tie, the lower digit wins. The hardware must do the same.
        return int(np.argmax(scores)), scores, hidden
