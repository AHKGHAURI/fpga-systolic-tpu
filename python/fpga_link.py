"""Step 5: run pictures on the real FPGA over the USB-Blaster cable.

Run: python fpga_link.py      checks 100 test images on the board, number by
                              number, and compares its speed with Python's
Program the board with ../fpga/output_files/digit_tpu.sof first.

There is no Python fallback: every answer comes from the board, or you get a
LinkError. Needs Quartus; set QUARTUS_BIN if its bin folder isn't found.
"""
import os
import queue
import shutil
import subprocess
import threading
import time
from dataclasses import dataclass
from pathlib import Path

import numpy as np

from tpu_model import BUILD, INPUTS, OUTPUTS, TpuModel, read_mem

MARKER, RESULT_MARKER = 0xA5C3, 0x7D16      # the same as in the hardware
RESULT_BITS = 392
CLOCK_HZ = 50_000_000


class LinkError(Exception):
    pass


@dataclass
class Result:
    digit: int
    scores: np.ndarray
    cycles: int             # counted by the FPGA itself


def encode(image, number):
    """Picture -> hex text. The lowest bits are sent first."""
    data = np.asarray(image).astype(np.uint8).reshape(INPUTS).tobytes()
    value = int.from_bytes(data, "little") << 24 | number << 16 | MARKER
    return f"{value:0{(INPUTS + 3) * 2}x}"


def decode(text, number):
    """Hex text -> Result, or LinkError if it isn't the answer we asked for."""
    value = int(text, 16)

    def bits(high, low):
        return value >> low & (1 << (high - low + 1)) - 1

    if bits(15, 0) != RESULT_MARKER:
        raise LinkError("the board isn't running this design: program it first")
    if bits(28, 28):
        rate = f": {bits(71, 48):x} images per second" if bits(29, 29) else ""
        raise LinkError("speed test is on (SW9)" + rate)
    if bits(23, 16) != number:
        raise LinkError("no answer from the FPGA (is it held in reset?)")
    scores = np.array([bits(72 + 32 * n + 31, 72 + 32 * n)
                       for n in range(OUTPUTS)], dtype=np.uint32).astype(np.int32)
    return Result(bits(27, 24), scores, bits(47, 32))


def find_quartus():
    folder = os.environ.get("QUARTUS_BIN")
    if folder:
        return str(Path(folder) / "quartus_stp")
    found = shutil.which("quartus_stp")
    if found:
        return found
    for pattern in ("Applications/altera_lite/*/quartus/bin/quartus_stp",
                    "altera_lite/*/quartus/bin/quartus_stp",
                    "intelFPGA_lite/*/quartus/bin/quartus_stp"):
        places = sorted(Path.home().glob(pattern))
        if places:
            return str(places[-1])
    raise LinkError("Quartus not found: set QUARTUS_BIN to its bin folder")


class FpgaLink:
    def __init__(self):
        script = Path(__file__).with_name("jtag_server.tcl")
        try:
            self.process = subprocess.Popen(
                [find_quartus(), "-t", str(script)], text=True, bufsize=1,
                stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT)
        except OSError as e:
            raise LinkError(f"can't start Quartus: {e}") from e
        self.lines = queue.Queue()
        threading.Thread(target=self._read, daemon=True).start()
        self.number = 0
        try:
            self.board = self._reply("ready", 60)
        except LinkError:
            self.close()
            raise

    def _read(self):
        for line in self.process.stdout:
            if line.startswith("TPU "):
                self.lines.put(line[4:].strip())
        self.lines.put("error the link to the board closed")

    def _reply(self, want, seconds):
        try:
            kind, _, text = self.lines.get(timeout=seconds).partition(" ")
        except queue.Empty:
            self.close()            # a late reply must not be read next time
            raise LinkError("the cable stopped responding") from None
        if kind != want:
            raise LinkError(text)
        return text

    def run(self, image):
        self.number = self.number % 255 + 1     # 1..255; 0 means "no answer"
        try:
            self.process.stdin.write(encode(image, self.number) + "\n")
        except (OSError, ValueError) as e:
            raise LinkError("the link to the board closed") from e
        return decode(self._reply("result", 10), self.number)

    def close(self):
        self.process.kill()
        self.process.wait()


def main():
    images = read_mem(BUILD / "test_images.mem", np.int32).reshape(-1, INPUTS)
    tpu = TpuModel()
    start = time.perf_counter()
    expected = [tpu.run(image) for image in images]
    python_time = (time.perf_counter() - start) / len(images)

    print("Connecting to the board...")
    link = FpgaLink()
    print("Connected:", link.board)
    try:
        wrong = 0
        start = time.perf_counter()
        for image, (digit, scores, _) in zip(images, expected):
            r = link.run(image)
            wrong += r.digit != digit or (r.scores != scores).any()
        link_time = (time.perf_counter() - start) / len(images)
    finally:
        link.close()

    fpga_time = r.cycles / CLOCK_HZ
    print(f"Exactly the same as Python: {len(images) - wrong} of {len(images)}")
    print(f"FPGA:          {fpga_time * 1e6:8.1f} us per image ({r.cycles} cycles)")
    print(f"Python model:  {python_time * 1e6:8.1f} us per image")
    print(f"With the cable: {1 / link_time:.0f} pictures per second")
    if wrong:
        raise SystemExit(1)


if __name__ == "__main__":
    try:
        main()
    except LinkError as e:
        raise SystemExit(f"Error: {e}")
