# Rev D SDRAM bring-up for Model 2A

Use this profile for the first article with the ISSI IS42S16320F-6TL. It targets
the [companion cartridge project at 0560138](https://github.com/DanimanX/DeadOrPocket/tree/0560138/src/cart_fpga).
The preparation script uses a local checkout as a Git object store and writes a new directory.
It leaves the checkout untouched. It covers the Model 2A revision only.

## Reproduce

Start in the Analog Card repository with Python 3, Git, Verilator 5 and Quartus Prime Lite 25.1
available on PATH. The simulation needs a C++ compiler and make. Use a fresh destination.

```bash
set -e
profile="$PWD/hardware/fpga_pinout/bringup"
out="$(mktemp -d)/card"
python3 "$profile/prepare.py" ../DeadOrPocket "$out"
cd "$out/src/cart_fpga"
verilator --binary --timing -j 4 -Wno-fatal --top-module tb_sdram \
  "$profile/tb_sdram.sv" m2_compute_rtl/m2_sdram.sv
for delay in 5000 11000 16000; do
  obj_dir/Vtb_sdram +delay="$delay"
done
quartus_sh --flow compile cart_deadorpocket -c cart_deadorpocket
quartus_sta -t "$profile/check_timing.tcl"
```

Review `output_files/cart_deadorpocket.sta.summary`, unconstrained ports and
`sdram_timing.csv` before programming. The Tcl check reports the worst path in
each of five interface groups for setup and hold at each available corner.
It fails on missing paths or negative slack. It does not assess the Pocket bus.

## Why the profile differs

- Both devices share the 16-bit bus. A11 and A12 drive DQML and DQMH. Enable
  `MASK_ON_A` so byte writes preserve the unselected byte. U5 inverts chip select for U3.
- Keep the 50 MHz system and 25 MHz CPU clocks. Use 80 MHz for memory and
  forward that clock 8.281 ns later. The 100 MHz, 5 ns offset fit missed the
  U3 select setup budget by up to 2.092 ns in a post-fit check using the same
  external timing assumptions. Changing memory bandwidth can affect gameplay.
- At 80 MHz, 16,000 initialization clocks give 200 µs. The refresh counter
  runs through 550 inclusive, requesting refresh about every 6.89 µs. Verify
  service latency under peak load stays within the 8192 refreshes per 64 ms budget.
- The controller at this commit implements `cap_depth = CL + rd_lat_sel`
  for selectors 0–4. Its old port comment describes a different mapping.
  With CL2 and selector 3, a command issued on cycle 0 consumes the value of
  `dq_r` on cycle 5, sampled on cycle 4. The read constraint checks the
  second receiver edge after the SDRAM launch and holds against the next word.
  Do not add a compensating hold exception.
- The testbench models a four-word region on each device, byte writes, CL2
  return data and refresh command counts. Its delay parameter includes the
  flight and acquisition delays relative to the shifted clock. It checks the
  controller protocol, not the entire memory array or analog behavior.

## Timing assumptions

The [ISSI timing table](https://4donline.ihs.com/images/VipMasterIC/IC/ISSI/ISSI-S-A0025338953/ISSI-S-A0025351415-1.pdf?hkey=6D3A4C79FDBF58556ACFDE234799DDF0)
gives 1.5 ns setup, 0.8 ns hold, 6 ns CL2 access and 2.5 ns output hold for -6.
The [TI inverter table](https://www.ti.com/lit/ds/symlink/sn74lvc1g04.pdf)
allows 4.2 ns through U5 at 3.3 V in the higher load case. The select
constraint combines U3's worst setup and U2's direct hold.

[Route estimates](routes.csv) use centerline distances between KiCad pads.
Each layer change through a via counts as 1 mm. The longest clock plus DQ path
is about 104 mm. The largest absolute difference between clock and direct
signal routes is about 40 mm. At an assumed 6.7 ps/mm the SDC budgets 0.70 ns
round trip and 0.35 ns skew. Replace these assumptions with measured or extracted
delays including loading, stubs and edge quality for production. Regenerate
the table from the Analog Card root with KiCad 10's Python module.

```bash
python3 tools/sdram_lengths.py > hardware/fpga_pinout/bringup/routes.csv
```

## Recorded results

The Rev D Model 2A profile compiled under Quartus Prime Lite 25.1 for 5CEBA5F23C8.
The fitter used 24,270 ALMs (83%) and the 77 assigned pins matched the checked-in
pin report. Compilation reported 0 errors and 5,959 warnings. The minimum
slack in the full constrained timing summary was +0.091 ns.

All [40 SDRAM timing checks](sdram_timing.csv) had positive slack across the
four available 1.1 V fast/slow corners at 0 and 85 °C. The limiting case was
read hold at +0.676 ns. The separate Verilator test passed for delays of 5,
11 and 16 ns. Restoring the old mask or read-depth setting individually
caused the byte-write or alignment assertion to fail.

There are still 29 input and 31 output ports without external delay constraints,
including the cartridge interface and SPI. These results do not establish
timing closure for the complete system. Check the finished board with both
memory chips loaded. Measure signal integrity, byte ordering, bidirectional
turnaround and the actual clock/data relationship at the connector.
