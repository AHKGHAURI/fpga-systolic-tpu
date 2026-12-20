# digit-tpu

A small TPU-style neural network accelerator that recognises handwritten
digits on an FPGA. It is written in SystemVerilog for the Terasic DE10-Standard
(Cyclone V).

A network trained in PyTorch is converted to 8-bit whole numbers and run on an
8x8 systolic grid of multiply-add units. In simulation, the hardware matches
the Python model bit for bit.

## Results

| | |
|---|---|
| Network | 784 inputs, 32 hidden neurons (ReLU), 10 outputs |
| Time per image | 448 cycles, about 9 µs at 50 MHz (simulated) |
| Stored test images read correctly | 99 of 100 (simulated) |
| Logic | 853 of 41,910 ALMs (2%) |
| DSP blocks | 33 of 112 (29%) |
| RAM blocks | 127 of 553 (23%) |
| Timing | meets 50 MHz |

## How it works

1. The image is written into on-chip memory, 8 pixels per word.
2. The grid computes 8 neurons at a time, reading 8 inputs per cycle. Pixels
   move down the grid and sums move right.
3. Layer 1 results go through ReLU, a right shift and a cap at 127, so they fit
   in 8 bits again.
4. Layer 2 reuses the same grid to produce 10 scores, and the highest one wins.

## Live drawing (in development)

**Not built yet.** This section describes the design we are working towards.

You draw a digit on the laptop, and the FPGA updates its guess while you are
still drawing.

```
 draw_digit.py  -- picture, many times a second -->  JTAG receiver
   (laptop)               USB-Blaster cable               |
       ^                                                  v
       |                                              tpu_core --> HEX0 (guess)
       +------------ 10 scores, cycle count --------------+
```

1. `draw_digit.py` sends the current picture to the board many times a second.
2. The picture travels over the USB-Blaster cable that also programs the board,
   into a small JTAG receiver on the FPGA. The board's USB serial port is wired
   to the ARM processor, not to the FPGA logic, so JTAG is the simpler route.
3. The receiver writes the picture into `tpu_core` and starts it. The core
   already has the inputs this needs.
4. The FPGA shows its guess on HEX0 and sends back the 10 scores, which the
   laptop draws as live bars.

### Showing that the FPGA does the work

- **No Python fallback:** in live mode every answer comes from the board. Hold
  KEY[0] (reset) and the guesses stop.
- **Cycle counter:** the FPGA measures each run. Simulation gives 448 cycles,
  about 9 µs.
- **Speed test:** a switch runs the stored images non-stop and shows images per
  second, to compare with the Python model. The estimate is about 90,000 per
  second, including loading each image. The USB link is much slower than the
  grid, so live drawing alone does not show the chip's full speed.

### Progress

- [x] Accelerator core, matching the Python model in simulation
- [x] Demo with 100 stored images, compiled for the board
- [ ] Stored-image demo confirmed on the board
- [ ] JTAG receiver on the FPGA, with a testbench
- [ ] Live mode and score bars in `draw_digit.py`
- [ ] Cycle counter
- [ ] Speed test
- [ ] Live drawing confirmed on the board

## Folders

- `python/`: training, conversion to 8 bits, the reference model and a drawing app
- `build/`: the trained weights and test data
- `fpga/rtl/`: the hardware design
- `fpga/sim/`: testbenches and simulation scripts
- `fpga/digit_tpu.qpf`: the Quartus project

## Run on the board

Open `fpga/digit_tpu.qpf` in Quartus Prime Lite (built with 25.1), compile it,
then program the board with `fpga/output_files/digit_tpu.sof`. The trained
weights are included, so you don't need to run the Python steps first.

| Control | Use |
|---|---|
| SW[6:0] | image number in binary, 0 to 99 |
| KEY[1] | run |
| KEY[0] | reset |
| HEX5, HEX4 | image number |
| HEX2 | true digit |
| HEX0 | the FPGA's answer |
| LEDR[0] | finished |
| LEDR[9] | the answer is correct |

## Simulate

With [Verilator](https://www.veripool.org/verilator/) installed:

```sh
sh fpga/sim/run_verilator.sh
```

This checks all 100 stored images against the Python model's answers, then
tests the buttons and displays. `fpga/sim/run_questa.do` does the first check
in Questa.

## Train it again (optional)

```sh
python -m venv .venv
. .venv/bin/activate
pip install numpy pillow torch torchvision
cd python
python train.py        # train the network (downloads MNIST)
python quantize.py     # convert it to 8-bit whole numbers
python make_grid.py    # write the FPGA memory files and tpu_config.sv
```

Recompile in Quartus afterwards. `make_grid.py --rows 16 --cols 8` changes the
size of the grid.

`python draw_digit.py` opens a window where you can draw a digit. For now its
answers come from the Python model, not the FPGA.
