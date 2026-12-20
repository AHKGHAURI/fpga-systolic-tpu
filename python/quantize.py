"""Step 2: turn the decimal weights into 8-bit whole numbers for the FPGA.

Run:     python quantize.py        (after train.py)
Creates, in ../build:
  weights.mem, biases.mem, shift.mem   loaded into the FPGA
  test_images.mem     TESTS images, 784 lines each
  test_hidden.mem     32 correct layer 1 results per image
  test_scores.mem     10 correct scores per image
  test_digits.mem     1 correct FPGA answer per image
  test_labels.mem     1 true label per image
"""
import numpy as np

from tpu_model import (BUILD, GROUPS2, HIDDEN, INPUTS, LANES, OUTPUTS, TpuModel)
from train import load_mnist

TESTS = 100


def write_mem(name, values, bits):
    mask, digits = (1 << bits) - 1, bits // 4
    lines = [f"{int(v) & mask:0{digits}x}" for v in np.ravel(values)]
    (BUILD / name).write_text("\n".join(lines) + "\n")


def forward(x, w1, b1, w2, b2, shift):
    """Fast whole-number version that does many images at once."""
    hidden = np.minimum(np.maximum(x @ w1.T + b1, 0) >> shift, 127)
    return hidden, hidden @ w2.T + b2


def pack(w):
    """(neurons, inputs) -> 32-bit words, 4 neurons side by side."""
    words = []
    for g in range(0, len(w), LANES):
        b = w[g:g + LANES].astype(np.int64) & 0xFF
        words.append(b[0] | b[1] << 8 | b[2] << 16 | b[3] << 24)
    return np.concatenate(words)


def main():
    f = np.load(BUILD / "float_weights.npz")
    x_train, y_train = load_mnist(train=True)
    x_test, y_test = load_mnist(train=False)

    # Scale each layer so its largest weight becomes 127.
    s1 = 127 / np.abs(f["w1"]).max()
    s2 = 127 / np.abs(f["w2"]).max()
    w1 = np.round(f["w1"] * s1).astype(np.int32)
    w2 = np.round(f["w2"] * s2).astype(np.int32)
    b1 = np.round(f["b1"] * s1 * 127).astype(np.int32)

    def bias2(shift):
        return np.round(f["b2"] * s2 * s1 * 127 / 2**shift).astype(np.int32)

    # Layer 1 totals are too big for 8 bits, so they are shifted right.
    # Choose the shift on training images, never on the test images.
    def train_accuracy(shift):
        _, s = forward(x_train, w1, b1, w2, bias2(shift), shift)
        return np.mean(s.argmax(1) == y_train)

    shift = max(range(4, 18), key=train_accuracy)
    b2 = bias2(shift)

    float_h = np.maximum(x_test / 127 @ f["w1"].T + f["b1"], 0)
    float_acc = np.mean((float_h @ f["w2"].T + f["b2"]).argmax(1) == y_test)
    hidden, scores = forward(x_test, w1, b1, w2, b2, shift)
    print(f"Decimal weights:      {float_acc:.2%} on the test images")
    print(f"8-bit whole numbers:  {np.mean(scores.argmax(1) == y_test):.2%}")
    print(f"Layer 1 shift:        {shift}")

    # Largest total that could ever occur, to prove 32 bits is enough.
    worst = max((127 * np.abs(w).sum(1) + np.abs(b)).max()
                for w, b in ((w1, b1), (w2, b2)))
    print(f"Largest possible sum: {worst:,} "
          f"({int(worst).bit_length() + 1} bits needed, 32 available)")
    assert worst < 2**31

    spare = GROUPS2 * LANES - OUTPUTS
    write_mem("weights.mem", np.concatenate(
        [pack(w1), pack(np.pad(w2, ((0, spare), (0, 0))))]), 32)
    write_mem("biases.mem", np.concatenate([b1, np.pad(b2, (0, spare))]), 32)
    write_mem("shift.mem", [shift], 8)
    write_mem("test_images.mem", x_test[:TESTS], 8)
    write_mem("test_hidden.mem", hidden[:TESTS], 8)
    write_mem("test_scores.mem", scores[:TESTS], 32)
    write_mem("test_digits.mem", scores[:TESTS].argmax(1), 4)
    write_mem("test_labels.mem", y_test[:TESTS], 4)

    # Read the files back the way the FPGA will and compare every number.
    tpu = TpuModel()
    for i in range(len(x_test)):
        digit, s, h = tpu.run(x_test[i])
        assert (s == scores[i]).all() and (h == hidden[i]).all(), i
        assert digit == scores[i].argmax()
    print(f"File check:           all {len(x_test):,} images match exactly")
    print("Files saved in", BUILD)


if __name__ == "__main__":
    main()
