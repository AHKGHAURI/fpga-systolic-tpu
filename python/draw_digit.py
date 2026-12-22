"""Draw a digit and watch the FPGA TPU matrix multiplication live.

Run: python draw_digit.py --fpga     every answer comes from the board
     python draw_digit.py            no board needed: uses the Python model

For --fpga, program the board with ../fpga/output_files/digit_tpu.sof first.
"""
import argparse
import threading
import time

import numpy as np
from PIL import Image, ImageDraw, ImageTk

from fpga_link import CLOCK_HZ, FpgaLink, LinkError, Result
from tpu_model import GROUPS1, GROUPS2, HIDDEN, INPUTS, LANES, LAYER2_BASE, OUTPUTS, TpuModel

SIZE = 336        # drawing area, in screen pixels
BRUSH = 26
BARS = 250        # width of the score bars (includes exact INT32 score)
PANEL_W = 600     # width of the TPU matrix-multiply & weights inspector
PANEL_H = 524
STEP = 1 / 30     # seconds between pictures, if the cable keeps up

BG = "#0b1220"
CARD = "#131c2e"
BORDER = "#24324a"
WELL = "#0a0f1c"
FG = "#f8fafc"
MUTED = "#94a3b8"
GREEN = "#4ade80"
CYAN = "#38bdf8"
AMBER = "#fbbf24"
RED = "#f87171"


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


def unpack_weights(tpu):
    """Unpack weights.mem into W1 (784, 32), B1 (32,), W2 (32, 10), B2 (10,)."""
    w1 = np.zeros((INPUTS, HIDDEN), dtype=np.int64)
    for g in range(GROUPS1):
        w1[:, g * LANES:(g + 1) * LANES] = tpu.weights[g * INPUTS:(g + 1) * INPUTS]
    w2_full = np.zeros((HIDDEN, GROUPS2 * LANES), dtype=np.int64)
    for g in range(GROUPS2):
        start = LAYER2_BASE + g * HIDDEN
        w2_full[:, g * LANES:(g + 1) * LANES] = tpu.weights[start:start + HIDDEN]
    w2 = w2_full[:, :OUTPUTS]
    b1 = tpu.biases[:HIDDEN]
    b2 = tpu.biases[HIDDEN:HIDDEN + OUTPUTS]
    return w1, b1, w2, b2


def heatmap_photo(grid_28x28, signed=False, scale=3):
    """28x28 array -> scaled PhotoImage (grayscale for input, red/green for signed weights)."""
    arr = np.asarray(grid_28x28, dtype=np.float64).reshape(28, 28)
    rgb = np.zeros((28, 28, 3), dtype=np.uint8)
    if not signed:
        v = np.clip(arr * 2.0, 0, 255).astype(np.uint8)
        rgb[:, :, 0] = v
        rgb[:, :, 1] = v
        rgb[:, :, 2] = v
    else:
        lim = max(1.0, float(np.max(np.abs(arr))))
        norm = np.clip(arr / lim, -1.0, 1.0)
        pos = (np.maximum(norm, 0.0) * 255).astype(np.uint8)
        neg = (np.maximum(-norm, 0.0) * 255).astype(np.uint8)
        rgb[:, :, 0] = neg
        rgb[:, :, 1] = pos
        rgb[:, :, 2] = (pos // 3)
    img = Image.fromarray(rgb, mode="RGB").resize(
        (28 * scale, 28 * scale), Image.Resampling.NEAREST)
    return ImageTk.PhotoImage(img)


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
        self.state = ("Connecting...", None, 0, None)  # msg, result, rate, sent_image
        self.stop = threading.Event()

    def run(self):
        while not self.stop.is_set():
            try:
                link = self.connect()
            except LinkError as e:
                self.state = (f"Not connected: {e}", None, 0, None)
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
                self.state = (link.board, None, 0, None)
                last = None
                self.stop.wait(STEP)
                continue
            start = time.perf_counter()
            try:
                result = link.run(image)
            except LinkError as e:
                self.state = (str(e), None, 0, None)
                last = None
                if getattr(link, "process", None) and link.process.poll() is not None:
                    self.stop.wait(1)
                    return          # cable unplugged: connect again
                self.stop.wait(0.2)
                continue
            if last:
                rate = 0.9 * rate + 0.1 / (start - last) if rate else 1 / (start - last)
            last = start
            self.state = (link.board, result, rate, image)
            self.stop.wait(max(0, STEP - (time.perf_counter() - start)))


class App:
    def __init__(self, root, tk, connect, is_fpga):
        self.root = root
        self.tk = tk
        self.is_fpga = is_fpga
        self.last = None
        self.tpu_ref = TpuModel()
        self.w1, self.b1, self.w2, self.b2 = unpack_weights(self.tpu_ref)
        self._photo_refs = []

        root.title("tinyTPU DE10-Standard — Live FPGA Neural Network & Matrix Multiplication")
        root.configure(bg=BG)

        main = tk.Frame(root, bg=BG)
        main.pack(expand=True, padx=16, pady=14)

        # ---- Left column: drawing canvas + score bars + status ----
        left = tk.Frame(main, bg=BG)
        left.grid(row=0, column=0, sticky="n")

        tk.Label(left, text="DRAW A DIGIT (0–9)", font=("Segoe UI", 10, "bold"),
                 bg=BG, fg=CYAN).grid(row=0, column=0, sticky="w", pady=(0, 6))
        tk.Label(left, text="FPGA OUTPUT SCORES (INT32)", font=("Segoe UI", 10, "bold"),
                 bg=BG, fg=CYAN).grid(row=0, column=1, sticky="w", pady=(0, 6))

        self.canvas = tk.Canvas(left, width=SIZE, height=SIZE, bg="black",
                                cursor="crosshair", highlightthickness=1,
                                highlightbackground=BORDER)
        self.canvas.grid(row=1, column=0, padx=(0, 14))

        self.bars = tk.Canvas(left, width=BARS, height=SIZE, bg=WELL,
                              highlightthickness=1, highlightbackground=BORDER)
        self.bars.grid(row=1, column=1)

        # Status card below canvas
        status = tk.Frame(left, bg=CARD, highlightbackground=BORDER, highlightthickness=1)
        status.grid(row=2, column=0, columnspan=2, sticky="ew", pady=(14, 0))

        self.result = tk.Label(status, font=("Segoe UI", 22, "bold"), bg=CARD, fg=FG)
        self.result.pack(pady=(10, 2))

        self.badge = tk.Label(status, font=("Consolas", 10, "bold"), bg=CARD, fg=CYAN)
        self.badge.pack(pady=(0, 4))

        self.detail = tk.Label(status, font=("Consolas", 9), bg=CARD, fg=MUTED,
                               wraplength=SIZE + BARS - 20)
        self.detail.pack(pady=(0, 10))

        tk.Button(left, text="Clear Canvas", command=self.clear,
                  bg="#1e293b", fg=FG, activebackground="#334155",
                  activeforeground=FG, font=("Segoe UI", 10, "bold"),
                  relief="flat", bd=0, padx=22, pady=7, cursor="hand2").grid(
            row=3, column=0, columnspan=2, pady=(12, 0))

        # ---- Right column: Live TPU Matrix Multiplication & Weights Inspector ----
        right = tk.Frame(main, bg=BG)
        right.grid(row=0, column=1, padx=(18, 0), sticky="n")

        tk.Label(right, text="INSIDE THE FPGA: 8×8 SYSTOLIC TPU PIPELINE",
                 font=("Segoe UI", 10, "bold"), bg=BG, fg=CYAN).pack(anchor="w", pady=(0, 6))

        self.panel = tk.Canvas(right, width=PANEL_W, height=PANEL_H, bg=BG,
                               highlightthickness=0)
        self.panel.pack()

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
        message, result, rate, sent_img = self.worker.state
        if self.worker.image is None:
            result = None
            sent_img = None

        hidden, py_scores = None, None
        if result is not None and sent_img is not None:
            _, py_scores, hidden = self.tpu_ref.run(sent_img)

        if result:
            self.result.config(text=f"FPGA Prediction: {result.digit}"
                               if self.is_fpga else f"Prediction: {result.digit}",
                               fg=GREEN)
            if self.is_fpga and py_scores is not None:
                exact = np.array_equal(result.scores.astype(np.int64), py_scores)
                self.badge.config(
                    text=("✓ BIT-EXACT PROOF: FPGA == INT8 Model (10/10 scores)"
                          if exact else "✗ MISMATCH between FPGA and INT8 model!"),
                    fg=GREEN if exact else RED)
            else:
                self.badge.config(text="Software Reference Mode (run with --fpga for DE10)",
                                  fg=AMBER)
            if result.cycles:
                message += (f"\nFPGA Timer: {result.cycles} cycles "
                            f"({result.cycles / CLOCK_HZ * 1e6:.2f} µs @ 50 MHz)")
            message += f"   •   JTAG Link: {rate:.1f} fps"
        else:
            self.result.config(text="Draw a digit (0–9)"
                               if self.worker.image is None else "Waiting for FPGA...",
                               fg=FG)
            self.badge.config(text="Tip: Hold KEY[0] on DE10 to prove zero Python fallback"
                              if self.is_fpga else "", fg=CYAN)
        self.detail.config(text=message)
        self.show_bars(result)
        self.show_tpu_inspector(sent_img, hidden, result)
        self.root.after(int(STEP * 1000), self.refresh)

    def show_bars(self, result):
        """One bar per digit, with the exact signed INT32 score from the FPGA."""
        self.bars.delete("all")
        row = SIZE / 10
        for n in range(10):
            y = (n + 0.5) * row
            best = result is not None and n == result.digit
            self.bars.create_text(18, y, text=str(n), font=("Consolas", 13, "bold"),
                                  fill=GREEN if best else FG)
            if result is not None:
                low, high = int(result.scores.min()), int(result.scores.max())
                part = (int(result.scores[n]) - low) / max(1, high - low)
                bar_max = BARS - 110
                self.bars.create_rectangle(
                    36, y - 9, 38 + part * bar_max, y + 9, width=0,
                    fill=GREEN if best else "#334155")
                self.bars.create_text(
                    BARS - 8, y, anchor="e", text=f"{int(result.scores[n]):+,d}",
                    font=("Consolas", 9, "bold" if best else "normal"),
                    fill=GREEN if best else MUTED)

    def _card(self, y0, y1, title, accent=CYAN):
        c = self.panel
        c.create_rectangle(0, y0, PANEL_W - 1, y1, fill=CARD, outline=BORDER, width=1)
        c.create_rectangle(0, y0, 4, y1, fill=accent, width=0)
        c.create_text(14, y0 + 8, anchor="nw", text=title,
                      font=("Segoe UI", 9, "bold"), fill=accent)

    def show_tpu_inspector(self, img, hidden, result):
        """Clean 4-step visualization of X, W1, Hidden Layer, Layer 2 GEMM, and W2."""
        c = self.panel
        c.delete("all")
        self._photo_refs.clear()

        if img is None or hidden is None or result is None:
            self._card(0, PANEL_H - 1, "HOW THE FPGA CLASSIFIES YOUR DIGIT", CYAN)
            c.create_text(
                24, 54, anchor="nw",
                text="Draw a digit on the left to watch all 4 hardware stages live:\n\n"
                     "STEP 1  Input & Layer 1 Weights (X · W1 + B1)\n"
                     "        Your drawing is quantized to 784 INT8 pixels (0..127) and\n"
                     "        multiplied against 32 learned templates in the 8×8 grid.\n\n"
                     "STEP 2  Hidden Layer Activations (H[0..31])\n"
                     "        ReLU + right-shift (>> 11) produces 32 INT8 features.\n\n"
                     "STEP 3  Layer 2 Matrix Multiply (H · W2 + B2)\n"
                     "        Top multiply-accumulate (MAC) terms & exact FPGA score.\n\n"
                     "STEP 4  Layer 2 INT8 Weight Matrix (W2)\n"
                     "        Live weights showing why the winning digit beat digits 0–9.",
                font=("Consolas", 9), fill=MUTED)
            return

        # ==================== STEP 1: INPUT X & WEIGHT MAP W1 ====================
        self._card(0, 152, "STEP 1  •  LAYER 1:  X (1×784) × W1 (784×32) + B1", CYAN)

        best_h = int(np.argmax(hidden))
        ph_in = heatmap_photo(img, signed=False, scale=3)              # 84x84
        ph_w1 = heatmap_photo(self.w1[:, best_h], signed=True, scale=3)
        self._photo_refs.extend([ph_in, ph_w1])

        c.create_text(16, 30, anchor="nw", text="Input X (28×28)",
                      font=("Consolas", 8, "bold"), fill=FG)
        c.create_image(16, 46, anchor="nw", image=ph_in)
        c.create_text(16, 134, anchor="nw", text="INT8 pixels (0..127)",
                      font=("Consolas", 7), fill=MUTED)

        c.create_text(122, 30, anchor="nw", text=f"Weights W1[h{best_h:02d}]",
                      font=("Consolas", 8, "bold"), fill=FG)
        c.create_image(122, 46, anchor="nw", image=ph_w1)
        c.create_text(122, 134, anchor="nw", text="+green / −red",
                      font=("Consolas", 7), fill=MUTED)

        nz_in = int(np.count_nonzero(img))
        nz_h = int(np.count_nonzero(hidden))
        dot_h = int(img.astype(np.int64) @ self.w1[:, best_h])
        pre_h = int(self.b1[best_h]) + dot_h
        c.create_text(
            230, 32, anchor="nw",
            text=f"Systolic Schedule : 4 passes × 98 cycles\n"
                 f"Non-zero Pixels   : {nz_in} / 784\n"
                 f"Active Neurons    : {nz_h} / 32  (ReLU > 0)\n"
                 f"Strongest Neuron  : h[{best_h:02d}] = {int(hidden[best_h])}\n"
                 f"  X · W1[:,{best_h:02d}]     = {dot_h:+,d}\n"
                 f"  + Bias B1[{best_h:02d}]    = {pre_h:+,d}\n"
                 f"  >> {self.tpu_ref.shift} (÷{1 << self.tpu_ref.shift})    = {int(hidden[best_h])}",
            font=("Consolas", 8), fill=FG)

        # ==================== STEP 2: HIDDEN VECTOR H[0..31] ====================
        self._card(162, 246, "STEP 2  •  HIDDEN LAYER OUTPUT:  H[0..31] = ReLU((X·W1 + B1) >> 11)", GREEN)

        bar_x0, bar_y0, bar_w, bar_h = 16, 188, PANEL_W - 32, 38
        c.create_rectangle(bar_x0, bar_y0, bar_x0 + bar_w, bar_y0 + bar_h,
                           fill=WELL, outline=BORDER)
        step_x = bar_w / HIDDEN
        for i in range(HIDDEN):
            v = int(hidden[i])
            bh = (v / 127.0) * (bar_h - 4)
            x0 = bar_x0 + i * step_x + 1.5
            x1 = bar_x0 + (i + 1) * step_x - 1.5
            col = GREEN if i == best_h else (CYAN if v > 0 else "#1e293b")
            c.create_rectangle(x0, bar_y0 + bar_h - 2 - bh, x1, bar_y0 + bar_h - 2,
                               fill=col, width=0)
        for tick in (0, 8, 16, 24, 31):
            tx = bar_x0 + (tick + 0.5) * step_x
            c.create_text(tx, bar_y0 + bar_h + 3, anchor="n", text=f"h{tick}",
                          font=("Consolas", 7), fill=MUTED)

        # ==================== STEP 3: LAYER 2 GEMM PROOF ====================
        d = result.digit
        self._card(256, 366, f"STEP 3  •  LAYER 2 MATRIX MULTIPLY FOR WINNING DIGIT {d}", AMBER)

        prods = hidden * self.w2[:, d]
        order = np.argsort(-np.abs(prods))[:4]
        terms = [f"h[{i:02d}] ({int(hidden[i]):3d}) × w2 ({int(self.w2[i, d]):+4d}) = {int(prods[i]):+7,d}"
                 for i in order]
        total_mac = int(self.b2[d]) + int(prods.sum())
        fpga_score = int(result.scores[d])

        c.create_text(16, 282, anchor="nw", text="Top 4 Multiply-Accumulate (MAC) Terms:",
                      font=("Consolas", 8, "bold"), fill=MUTED)
        c.create_text(16, 298, anchor="nw", text="\n".join(terms),
                      font=("Consolas", 8), fill=FG)

        # Right summary box inside Step 3
        bx0, by0, bx1, by1 = 354, 282, PANEL_W - 14, 356
        c.create_rectangle(bx0, by0, bx1, by1, fill=WELL, outline=BORDER)
        c.create_text(
            bx0 + 10, by0 + 8, anchor="nw",
            text=f"Bias B2[{d}]    : {int(self.b2[d]):+,d}\n"
                 f"Sum (all 32)  : {total_mac:+,d}\n"
                 f"FPGA Returned : {fpga_score:+,d}",
            font=("Consolas", 9, "bold"), fill=GREEN if total_mac == fpga_score else RED)

        # ==================== STEP 4: LAYER 2 WEIGHT MATRIX (ALL 10 DIGITS) ====================
        self._card(376, PANEL_H - 1, "STEP 4  •  LAYER 2 WEIGHTS W2 (Top 6 Hidden × All Digits d0–d9)", CYAN)

        top6 = np.argsort(-hidden)[:6]
        gx0, gy0, cw, ch = 76, 420, 51, 15
        for col_i in range(OUTPUTS):
            cx = gx0 + col_i * cw + cw / 2
            c.create_text(cx, gy0 - 5, anchor="s", text=f"d{col_i}",
                          font=("Consolas", 8, "bold"),
                          fill=GREEN if col_i == d else MUTED)
        for r_idx, h_idx in enumerate(top6):
            ry = gy0 + r_idx * ch
            c.create_text(gx0 - 6, ry + ch / 2, anchor="e",
                          text=f"h{int(h_idx):02d} ({int(hidden[h_idx]):2d})",
                          font=("Consolas", 7, "bold"), fill=CYAN)
            for col_i in range(OUTPUTS):
                wval = int(self.w2[h_idx, col_i])
                cell_bg = "#14532d" if wval > 25 else ("#7f1d1d" if wval < -25 else WELL)
                outline_c = GREEN if col_i == d else "#1e293b"
                c.create_rectangle(gx0 + col_i * cw, ry,
                                   gx0 + (col_i + 1) * cw - 2, ry + ch - 2,
                                   fill=cell_bg, outline=outline_c)
                c.create_text(gx0 + col_i * cw + cw / 2 - 1, ry + ch / 2 - 1,
                              text=f"{wval:+d}", font=("Consolas", 7, "bold" if col_i == d else "normal"),
                              fill=GREEN if col_i == d else FG)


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
    app = App(window, tk, FpgaLink if args.fpga else PythonModel, args.fpga)
    window.mainloop()
    app.worker.stop.set()
    app.worker.join(timeout=3)
