# Basys 3 board self-test

Checks that the board, the USB link and Vivado all work before the PIO engine goes on it.

## Files

| File | What it is |
|---|---|
| `basys3_board_test.v` | The test design |
| `basys3_board_test.xdc` | Pin locations (from Digilent's Basys-3-Master.xdc) |
| `build.tcl` | Synthesis, place, route and bitstream in one go |
| `program.tcl` | Sends the bitstream to the board over USB |

## Run it

1. Plug the Basys 3 into the PC with the micro-USB cable. Set the power switch to ON.
2. Open Vivado. In the **Tcl Console** at the bottom, type:
   ```tcl
   cd C:/Users/siddh/Desktop/asic/fpga/basys3_board_test
   source build.tcl
   ```
   This takes a few minutes. It ends with `Bitstream: .../out/basys3_board_test.bit`.
3. Then:
   ```tcl
   source program.tcl
   ```

Use forward slashes `/` in the path, even on Windows.

## What you should see

| Check | Expected |
|---|---|
| LED 15 | Blinks once per second (clock is OK) |
| Switches 0–14 | Each one turns on the LED above it |
| Display | Counts up in hex: 0000, 0001, ... 10 steps per second |
| Hold **up** button | Every segment and dot lights: `8.8.8.8.` |
| Hold **down** button | The count stops |
| Press **centre** button | The count goes back to `0000` |

If all six work, the board is fine.

The design is lost when power goes off. That is normal: it is loaded into the FPGA's RAM, not its flash.
