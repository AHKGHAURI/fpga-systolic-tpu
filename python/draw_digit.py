"""Step 3: draw a digit and see what the 8-bit network thinks it is.

Run: python draw_digit.py          (after quantize.py)

For now the answer comes from the Python copy of the FPGA's maths. Each
prediction also saves ../build/drawn_image.mem, the exact 784 numbers the
FPGA will receive once the USB link is built.
"""
import numpy as np
from PIL import Image, ImageDraw

from tpu_model import BUILD, TpuModel

SIZE = 336        # drawing area, in screen pixels
BRUSH = 26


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


class App:
    def __init__(self, root, tk):
        self.tpu = TpuModel()
        self.last = None
        root.title("Draw a digit")
        self.canvas = tk.Canvas(root, width=SIZE, height=SIZE, bg="black",
                                cursor="crosshair", highlightthickness=0)
        self.canvas.pack(padx=12, pady=12)
        self.result = tk.Label(root, text="Draw a digit, 0 to 9",
                               font=("sans", 18))
        self.result.pack()
        tk.Button(root, text="Clear", command=self.clear).pack(pady=12)
        self.canvas.bind("<Button-1>", self.draw)
        self.canvas.bind("<B1-Motion>", self.draw)
        self.canvas.bind("<ButtonRelease-1>", self.predict)
        self.clear()

    def clear(self):
        self.canvas.delete("all")
        self.picture = Image.new("L", (SIZE, SIZE), 0)
        self.pen = ImageDraw.Draw(self.picture)
        self.result.config(text="Draw a digit, 0 to 9")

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

    def predict(self, _event):
        self.last = None
        image = clean_up(self.picture)
        if image is None:
            return
        (BUILD / "drawn_image.mem").write_text(
            "\n".join(f"{p:02x}" for p in image) + "\n")
        digit, scores, _ = self.tpu.run(image)
        second = int(np.argsort(scores)[-2])
        self.result.config(text=f"I think it's {digit}   (next guess: {second})")


if __name__ == "__main__":
    try:
        import tkinter as tk
    except ModuleNotFoundError:
        raise SystemExit("The drawing window needs tkinter. On Fedora: "
                         "sudo dnf install python3-tkinter\n"
                         "On Ubuntu: sudo apt install python3-tk")
    window = tk.Tk()
    App(window, tk)
    window.mainloop()
