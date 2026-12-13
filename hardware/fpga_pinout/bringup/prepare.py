#!/usr/bin/env python3
"""Prepare an isolated Model 2A cartridge build for a Rev D first article."""
import argparse
from pathlib import Path
import shutil
import subprocess

HERE = Path(__file__).resolve().parent
REV = "0560138f383fa0bc6644db3f39f76eeb568818fa"


def edit(path, replacements):
    text = path.read_text()
    for old, new in replacements:
        if old not in text:
            raise ValueError(f"Expected {old!r} in {path}")
        text = text.replace(old, new)
    path.write_text(text)


def prepare(repo, dest):
    # Export tracked files at the tested revision, ignoring local edits and caches.
    dest.mkdir(parents=True, exist_ok=False)
    archive = dest / "input.zip"
    subprocess.run(["git", "-C", str(repo), "archive", "--format=zip", "-o", str(archive),
                    REV, "src/cart_rtl", "src/cart_fpga/cart_rtl", "src/cart_fpga/m2_compute_rtl",
                    "src/cart_fpga/cart_constraints.sdc", "src/cart_fpga/cart_deadorpocket.qsf",
                    "src/cart_fpga/cart_deadorpocket.qip", "src/cart_fpga/cart_deadorpocket.qpf"], check=True)
    shutil.unpack_archive(archive, dest)
    archive.unlink()
    fpga = dest / "src/cart_fpga"
    shutil.copyfile(HERE.parent / "replicant_card_pinout.tcl", fpga / "cart_pinout.tcl")
    rtl = fpga / "cart_rtl"
    edit(rtl / "m2_cart_top.sv", [
        (".DUAL     ( 1'b1 ),", ".DUAL     ( 1'b1 ),\n\t\t.MASK_ON_A( 1'b1 ),\n\t\t.INIT_NOP ( 16000 ),"),
        (".T_REFI   ( 780 )", ".T_REFI   ( 550 )"),
        (".rd_lat_sel ( 3'd1 )", ".rd_lat_sel ( 3'd3 )"),
        ("100 MHz", "80 MHz"), ("100.0 MHz", "80.0 MHz"),
    ])
    edit(rtl / "m2_cart_pll.sv", [
        ("100.000", "80.000"), ("5000 ps", "8281 ps"), ("+180 deg", "+238.5 deg"),
        ("C0 = 8", "C0 = 10"), ("C1 = 8", "C1 = 10"),
        *[(f"c_cnt_{half}_div{i}(4)", f"c_cnt_{half}_div{i}(5)")
          for i in range(2) for half in ("lo", "hi")],
    ])
    with (fpga / "cart_constraints.sdc").open("a") as out:
        out.write("\n" + (HERE / "sdram.sdc").read_text())
    print(f"Prepared {fpga}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("checkout", type=Path, help="DeadOrPocket git checkout")
    parser.add_argument("destination", type=Path, help="new output directory")
    args = parser.parse_args()
    prepare(args.checkout.resolve(), args.destination.resolve())
