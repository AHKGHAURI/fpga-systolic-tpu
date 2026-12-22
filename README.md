# fpga-systolic-tpu

An 8×8 INT8 systolic-array TPU neural network accelerator that recognises handwritten
digits on an FPGA in real time. Written in SystemVerilog for the **Terasic DE10-Standard**
(Cyclone V `5CSXFC6D6F31C6`), built in collaboration with `haseeb6111` (`tinyTPU_DE10`).

A network trained in PyTorch is quantized to 8-bit integers and executed on an
8×8 systolic grid of multiply-add units. Both in simulation and **verified live on
hardware**, the FPGA matches the Python INT8 reference model bit-for-bit (10/10 scores).

## Results

| | |
|---|---|
| Network | 784 inputs, 32 hidden neurons (ReLU), 10 outputs |
| Time per image | 448 cycles, 8.96 µs at 50 MHz (hardware verified) |
| Stored test images read correctly | 99 of 100 (simulated & hardware) |
| Logic | 1,258 of 41,910 ALMs (3%) |
| DSP blocks | 33 of 112 (29%) |
| RAM blocks | 127 of 553 (23%) |
| Speed test | 90,909–90,910 images per second (hardware verified) |
| Timing | meets 50 MHz (+9.96 ns setup slack) |

## How it works

1. The image is written into on-chip memory, 8 pixels per word.
2. The grid computes 8 neurons at a time, reading 8 inputs per cycle. Pixels
   move down the grid and sums move right.
3. Layer 1 results go through ReLU, a right shift and a cap at 127, so they fit
   in 8 bits again.
4. Layer 2 reuses the same grid to produce 10 scores, and the highest one wins.

## Live drawing & TPU matrix-multiply inspector

Draw a digit on the laptop, and the FPGA updates its guess while you are still
drawing — alongside a live 4-step **Systolic TPU Pipeline Inspector** showing the
28×28 quantized input `X`, Layer 1 weight map `W1`, 32 ReLU hidden activations `H`,
Layer 2 MAC terms, full `W2` weight matrix (`d0`–`d9`), and bit-exact FPGA verification.
**Confirmed working on real DE10-Standard hardware on Windows and Linux.**

```
 draw_digit.py  -- picture, up to 30 a second -->  jtag_link
   (laptop)             USB-Blaster cable              |
       ^                                               v
       |                                           tpu_core --> HEX0 (guess)
       +---------- 10 scores, cycle count -------------+
```

1. Program the board (see below) and leave the USB-Blaster cable connected.
2. Check the link. This runs 100 images on the board and compares every score
   with Python: `python python/fpga_link.py`
3. Start drawing: `python python/draw_digit.py --fpga`

Without `--fpga`, the same window uses the Python model, so no board is needed.

The laptop side needs Quartus, numpy, pillow and tkinter. If Quartus isn't
found, set `QUARTUS_BIN` to its `bin` folder.

### Showing that the FPGA does the work

- **No Python fallback:** in live mode every answer comes from the board. Hold
  KEY[0] (reset) and the guesses stop.
- **Cycle counter:** the FPGA measures each run. The drawing window shows the
  result: 448 cycles, about 9 µs, in simulation.
- **Speed test:** SW[9] runs the stored images non-stop and shows images per
  second on the displays, including the time to load each one. `fpga_link.py`
  prints the Python model's time to compare. The USB link is much slower than the
  grid, so live drawing alone does not show the chip's full speed.

### Progress

- [x] Accelerator core, matching the Python model in simulation
- [x] Demo with 100 stored images, compiled for the board
- [x] Stored-image demo confirmed on the board
- [x] JTAG receiver on the FPGA, with a testbench
- [x] Live mode, score bars, and 4-step matrix-multiply inspector in `draw_digit.py`
- [x] Windows `quartus_stp` JTAG server support (`stderr` unbuffered output)
- [x] Cycle counter
- [x] Speed test (90,909 images/sec confirmed on board)
- [x] Live drawing confirmed on the board (bit-exact 10/10 scores)

## Folders

- `python/`: training, conversion to 8 bits, the reference model, the drawing
  app and the link to the board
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
| SW[9] | speed test: images per second on all six displays |
| SW[6:0] | image number in binary, 0 to 99 |
| KEY[1] | run |
| KEY[0] | reset |
| HEX5, HEX4 | image number |
| HEX2 | true digit |
| HEX0 | the FPGA's answer |
| LEDR[0] | finished |
| LEDR[8] | showing a live picture |
| LEDR[9] | the answer is correct (speed test: all match Python) |

## Simulate

With [Verilator](https://www.veripool.org/verilator/) installed:

```sh
sh fpga/sim/run_verilator.sh
```

This checks all 100 stored images against the Python model's answers, then
tests the buttons, displays, live link and speed test. `fpga/sim/run_questa.do` does the first check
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
