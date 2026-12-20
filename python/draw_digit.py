"""Draw a digit and watch the guess change while you draw.

Run: python draw_digit.py --fpga     every answer comes from the board
     python draw_digit.py            no board needed: uses the Python model

For --fpga, program the board with ../fpga/output_files/digit_tpu.sof first.
"""
import argparse
import threading
import time

import numpy as np
from PIL import Image, ImageDraw

from fpga_link import CLOCK_HZ, FpgaLink, LinkError, Result
from tpu_model import TpuModel

SIZE = 336        # drawing area, in screen pixels
BRUSH = 26
BARS = 240        # width of the score bars
STEP = 1 / 30     # seconds between pictures, if the cable keeps up


def clean_up(picture):
    """White-on-black picture of any size -> 784 whole numbers, MNIST style:
    the digit is fitted in a 20x20 box and centred by its weight in 28x28."""
    box = picture.getbbox()
    if box is None:
        return None
    digit = picture.crop(box)
    scale = 20 / max(digit.size)
    digit = digit.resize([max(1, round(n * scale)) for n in digit.size],
                         Image.Resampling.LANCZOS)
    a = np.asarray(digit, dtype=np.float64)
    rows, cols = np.indices(a.shape)
    total = a.sum()
    if total == 0:
        return None
    h, w = a.shape
    top = int(np.clip(round(14 - (rows * a).sum() / total), 0, 28 - h))
    left = int(np.clip(round(14 - (cols * a).sum() / total), 0, 28 - w))
    out = np.zeros((28, 28), dtype=np.uint8)
    out[top:top + h, left:left + w] = a
    return (out >> 1).reshape(784)


class PythonModel:
    """Stands in for the board when there isn't one."""
    board = "Python model (not the FPGA)"

    def __init__(self):
        self.tpu = TpuModel()

    def run(self, image):
        digit, scores, _ = self.tpu.run(image)
        return Result(digit, scores, 0)

    def close(self):
        pass


class Worker(threading.Thread):
    """Keeps sending the newest picture, so drawing never waits for the cable."""

    def __init__(self, connect):
        super().__init__(daemon=True)
        self.connect = connect
        self.image = None           # newest picture, or None if empty
        self.state = ("Connecting...", None, 0)     # message, result, rate
        self.stop = threading.Event()

    def run(self):
        while not self.stop.is_set():
            try:
                link = self.connect()
            except LinkError as e:
                self.state = (f"Not connected: {e}", None, 0)
                self.stop.wait(2)
                continue
            try:
                self.use(link)
            finally:
                link.close()

    def use(self, link):
        rate, last = 0, None
        while not self.stop.is_set():
            image = self.image
            if image is None:
                self.state = (link.board, None, 0)
                last = None
                self.stop.wait(STEP)
                continue
            start = time.perf_counter()
            try:
                result = link.run(image)
            except LinkError as e:
                self.state = (str(e), None, 0)
                last = None
                if getattr(link, "process", None) and link.process.poll() is not None:
                    self.stop.wait(1)
                    return          # cable unplugged: connect again
                self.stop.wait(0.2)
                continue
            if last:
                rate = 0.9 * rate + 0.1 / (start - last) if rate else 1 / (start - last)
            last = start
            self.state = (link.board, result, rate)
            self.stop.wait(max(0, STEP - (time.perf_counter() - start)))


class App:
    def __init__(self, root, tk, connect):
        self.root = root
        self.last = None
        root.title("Draw a digit")
        root = tk.Frame(root)
        root.pack(expand=True)          # stay in the middle of a big window
        self.canvas = tk.Canvas(root, width=SIZE, height=SIZE, bg="black",
                                cursor="crosshair", highlightthickness=0)
        self.canvas.grid(row=0, column=0, padx=12, pady=12)
        self.bars = tk.Canvas(root, width=BARS, height=SIZE, bg="black",
                              highlightthickness=0)
        self.bars.grid(row=0, column=1, padx=(0, 12), pady=12)
        self.result = tk.Label(root, font=("sans", 22))
        self.result.grid(row=1, column=0, columnspan=2)
        self.detail = tk.Label(root, font=("sans", 11), wraplength=SIZE + BARS)
        self.detail.grid(row=2, column=0, columnspan=2)
        tk.Button(root, text="Clear", command=self.clear).grid(
            row=3, column=0, columnspan=2, pady=12)
        self.canvas.bind("<Button-1>", self.draw)
        self.canvas.bind("<B1-Motion>", self.draw)
        self.canvas.bind("<ButtonRelease-1>", self.lift)
        self.worker = Worker(connect)
        self.clear()
        self.worker.start()
        self.refresh()

    def clear(self):
        self.canvas.delete("all")
        self.picture = Image.new("L", (SIZE, SIZE), 0)
        self.pen = ImageDraw.Draw(self.picture)
        self.changed = True

    def draw(self, event):
        x, y, r = event.x, event.y, BRUSH / 2
        if self.last:
            self.canvas.create_line(*self.last, x, y, fill="white",
                                    width=BRUSH, capstyle="round")
            self.pen.line([self.last, (x, y)], fill=255, width=BRUSH)
        self.canvas.create_oval(x - r, y - r, x + r, y + r,
                                fill="white", outline="white")
        self.pen.ellipse([x - r, y - r, x + r, y + r], fill=255)
        self.last = (x, y)
        self.changed = True

    def lift(self, _event):
        self.last = None

    def refresh(self):
        """Hand over the newest picture and show the newest answer."""
        if self.changed:
            self.worker.image = clean_up(self.picture)
            self.changed = False
        message, result, rate = self.worker.state
        if self.worker.image is None:
            result = None
        if result:
            self.result.config(text=f"I think it's {result.digit}")
            if result.cycles:
                message += (f"\n{result.cycles} cycles = "
                            f"{result.cycles / CLOCK_HZ * 1e6:.1f} us on the FPGA")
            message += f"\n{rate:.0f} pictures per second"
        else:
            self.result.config(text="Draw a digit, 0 to 9"
                               if self.worker.image is None else "No answer")
        self.detail.config(text=message)
        self.show_bars(result)
        self.root.after(int(STEP * 1000), self.refresh)

    def show_bars(self, result):
        """One bar per digit, from the lowest score to the highest."""
        self.bars.delete("all")
        row = SIZE / 10
        for n in range(10):
            y = (n + 0.5) * row
            best = result is not None and n == result.digit
            self.bars.create_text(18, y, text=str(n), font=("sans", 14),
                                  fill="#4ade80" if best else "white")
            if result is not None:
                low, high = int(result.scores.min()), int(result.scores.max())
                part = (int(result.scores[n]) - low) / max(1, high - low)
                self.bars.create_rectangle(
                    36, y - 9, 37 + part * (BARS - 50), y + 9, width=0,
                    fill="#4ade80" if best else "#64748b")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--fpga", action="store_true",
                        help="get every answer from the board")
    args = parser.parse_args()
    try:
        import tkinter as tk
    except ModuleNotFoundError:
        raise SystemExit("The drawing window needs tkinter. On Fedora: "
                         "sudo dnf install python3-tkinter\n"
                         "On Ubuntu: sudo apt install python3-tk")
    window = tk.Tk()
    app = App(window, tk, FpgaLink if args.fpga else PythonModel)
    window.mainloop()
    app.worker.stop.set()
    app.worker.join(timeout=3)
