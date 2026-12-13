#!/usr/bin/env python3
"""
Replicant Card (Rev D) - By DanimanX - PCB builder (KiCad 10 pcbnew API).

Single source of truth for the fabricated board:
  * full netlist (every pad of every part; FPGA balls from the Quartus .pin report in hardware/fpga_pinout/)
  * placement, BGA dog-bone fan-out, plane stitching, planes, JLCPCB 6-layer design rules
  * Specctra DSN export / SES import for Freerouting, post-route GND stitching and silkscreen branding
  * DRC-gated fabrication outputs (Gerbers, drills, BOM, CPL) in hardware/jlcpcb/

Usage
  python3 tools/build_card_pcb.py build
  python3 tools/build_card_pcb.py dsn  OUT.dsn
  python3 tools/build_card_pcb.py import IN.ses
  python3 tools/build_card_pcb.py fab
"""

import csv
import math
import os
import re
import subprocess
import sys
from pathlib import Path

import pcbnew

ROOT = Path(__file__).resolve().parent.parent


def _load_pinout():
    """(signal, ball, bank, dir, strength, note) from the locked Quartus assignments."""
    rows, note, bank = [], "", ""
    for line in (ROOT / "hardware/fpga_pinout/replicant_card_pinout.tcl").read_text().splitlines():
        m = re.match(r"# (.*) \(Bank (\w+)\)$", line)
        if m:
            note, bank = m.group(1), m.group(2)
            continue
        m = re.match(r"set_location_assignment PIN_(\w+) -to (\S+)", line)
        if m:
            rows.append((m.group(2), m.group(1), bank, "", "", note))
    return rows


PINOUT = _load_pinout()

PROJ = ROOT / "hardware/replicant_card"
LIB = PROJ / "replicant.pretty"
PCB = PROJ / "replicant_card.kicad_pcb"
PIN_REPORT = ROOT / "hardware/fpga_pinout/5CEBA5F23C8_quartus.pin"
FAB = ROOT / "hardware/jlcpcb"
BRAND_FILE = "ReplicantCard_RevD"

MM = pcbnew.FromMM
V = lambda x, y: pcbnew.VECTOR2I(MM(x), MM(y))  # noqa: E731

# --------------------------------------------------------------------------------------
# Board outline (KiCad coordinates, mm). Upper body 57.5 x 64, Pocket tongue 52 x 12.
# --------------------------------------------------------------------------------------
OUTLINE = [(100.0, 100.0), (157.5, 100.0), (157.5, 164.0), (154.75, 164.0), (154.75, 176.0),
           (102.75, 176.0), (102.75, 164.0), (100.0, 164.0)]
BGA_C = (128.75, 129.0)
BGA_ROWS = "A B C D E F G H J K L M N P R T U V W Y AA AB".split()

# --------------------------------------------------------------------------------------
# Net helpers
# --------------------------------------------------------------------------------------
def sig_net(sig):
    """'sdram_a[3]' -> 'SDRAM_A3', 'cart_bank1[0]' -> 'CART_BANK1_0'."""
    s = sig.upper().replace("[", "_" if sig.startswith("cart") else "").replace("]", "")
    return s


EDGE_OF = {}          # FPGA signal -> Pocket edge pin number
for sig, ball, bank, d, st, note in PINOUT:
    m = re.search(r"Pocket Pin (\d+)", note)
    if m:
        EDGE_OF[sig] = int(m.group(1))
assert len(EDGE_OF) == 30
for bank, pin in ((3, 6), (2, 14), (1, 22)):
    assert all(EDGE_OF[f"cart_bank{bank}[{i}]"] == pin + i for i in range(8))

# Bus order used for the translators and the series-resistor arrays
BANK0_IN = ["cart_bank0[7]", "cart_bank0[6]", "cart_bank0[5]", "cart_bank0[4]", "cart_pin30"]
BIDIR = {15: [f"cart_bank3[{i}]" for i in range(8)],
         16: [f"cart_bank2[{i}]" for i in range(8)],
         17: [f"cart_bank1[{i}]" for i in range(8)]}
BUS_ORDER = BANK0_IN + BIDIR[15] + BIDIR[16] + BIDIR[17] + ["cart_pin31"]
assert sorted(BUS_ORDER) == sorted(EDGE_OF)


def edge(sig):
    return f"EDGE_P{EDGE_OF[sig]}"


def tb(sig):
    return "TB_" + sig_net(sig)


# --------------------------------------------------------------------------------------
# FPGA ball -> net from the Quartus pin report
# --------------------------------------------------------------------------------------
FPGA_FIXED = {
    "RREF": "RREF", "nCONFIG": "RESET_N", "nSTATUS": "NSTATUS", "CONF_DONE": "CONF_DONE",
    "nCE": "GND", "DCLK": "AS_DCLK", "nCSO, DATA4": "AS_NCS",
    "AS_DATA0, ASDO, DATA0": "AS_DATA0", "AS_DATA1, DATA1": "AS_DATA1",
    "AS_DATA2, DATA2": "AS_DATA2", "AS_DATA3, DATA3": "AS_DATA3",
    "TCK": "JTAG_TCK", "TMS": "JTAG_TMS", "TDI": "JTAG_TDI", "TDO": "JTAG_TDO",
    # MSEL[4:0] = 10010 : Active Serial x4, fast POR
    "MSEL4": "+3V3", "MSEL3": "GND", "MSEL2": "GND", "MSEL1": "+3V3", "MSEL0": "GND",
    "ext_rst_n": "RESET_N", "clk_50m": "CLK_50M",
    "sd_sck": "SD_CLK", "sd_cs_n": "SD_DAT3", "sd_mosi": "SD_CMD", "sd_miso": "SD_DAT0",
}


def fpga_ball_nets():
    nets = {}
    assigned = {ball: sig for sig, ball, *_ in PINOUT}
    for line in PIN_REPORT.read_text().splitlines():
        p = [x.strip() for x in line.split(":")]
        if len(p) < 7 or not re.fullmatch(r"[A-Z]{1,2}\d{1,2}", p[1]):
            continue
        name, ball = p[0], p[1]
        if ball in assigned:
            assert assigned[ball] == name, (ball, assigned[ball], name)
        if name.startswith("GND"):
            net = "GND"
        elif name == "VCC":
            net = "+1V1"
        elif name.startswith(("VCCIO", "VCCPD", "VCCPGM")):
            net = "+3V3"
        elif name == "VCC_AUX" or name == "VCCBAT":
            net = "+2V5_AUX"
        elif name == "VCCA_FPLL":
            net = "+2V5_PLL"
        elif name.startswith("VREF"):
            net = "GND"                       # unused VREF -> GND (Cyclone V pin guidelines)
        elif name.startswith("RESERVED") or name in ("NC", "DNU"):
            continue                          # leave unconnected
        elif name in FPGA_FIXED:
            net = FPGA_FIXED[name]
        elif name.startswith("led_status"):
            net = "LED_S" + name[-2]
        elif name.startswith(("sdram_", "cart_")):
            net = sig_net(name)
        else:
            raise SystemExit(f"unhandled FPGA ball {ball} {name}")
        nets[ball] = net
    assert len(nets) > 250, len(nets)
    return nets


# --------------------------------------------------------------------------------------
# Parts: (ref, footprint, value, mpn, lcsc, side, x, y, rot, {pad: net}, note)
# side "T"/"B"; positions in KiCad mm; x=None -> auto-placed near `near` (decoupling/passives)
# --------------------------------------------------------------------------------------
PARTS = []
AUTO = []   # (ref, fp, value, mpn, lcsc, side, near_xy, {pad: net}, note)


def part(ref, fp, value, mpn, lcsc, side, x, y, rot, pads, note=""):
    PARTS.append(dict(ref=ref, fp=fp, value=value, mpn=mpn, lcsc=lcsc, side=side, x=x, y=y, rot=rot,
                      pads=pads, note=note))


def auto(ref, fp, value, mpn, lcsc, side, near, pads, note=""):
    AUTO.append(dict(ref=ref, fp=fp, value=value, mpn=mpn, lcsc=lcsc, side=side, near=near,
                     pads=pads, note=note))


R0402, C0402, C0603, C0805 = ("R_0402_1005Metric", "C_0402_1005Metric", "C_0603_1608Metric",
                              "C_0805_2012Metric")
RES = {  # value -> (mpn, lcsc)
    "33R": ("YC124-JR-0733RL", "C125323"), "2k": ("0402WGF2001TCE", "C4109"),
    "5.1k": ("0402WGF5101TCE", "C25905"), "150k": ("0402WGF1503TCE", "C25755"),
    "100k": ("0402WGF1003TCE", "C25741"), "10k": ("0402WGF1002TCE", "C25744"),
    "47k": ("0402WGF4702TCE", "C25792"), "1k": ("0402WGF1001TCE", "C11702"),
    "1.5k": ("0402WGF1501TCE", "C25867"), "15k": ("0402WGF1502TCE", "C25756"),
    "30.1k": ("0402WGF3012TCE", "C29402"), "120k": ("0402WGF1203TCE", "C25750"),
    "316k": ("0402WGF3163TCE", "C25777"), "68k": ("CQ02WGF6802TCE", "C2759777"),
    "3.24k": ("0402WGF3241TCE", "C11457"),
}
CAP = {"100nF": (C0402, "CL05B104KO5NNNC", "C1525"), "10uF": (C0603, "CL10A106KP8NNNC", "C19702"),
       "22uF": (C0805, "CL21A226MAQNNNE", "C45783")}


def R(ref, val, a, b, side="T", x=None, y=None, rot=0, near=None, note=""):
    mpn, lcsc = RES[val]
    if x is None:
        auto(ref, R0402, val, mpn, lcsc, side, near, {"1": a, "2": b}, note)
    else:
        part(ref, R0402, val, mpn, lcsc, side, x, y, rot, {"1": a, "2": b}, note)


def C(ref, val, a, b="GND", side="T", x=None, y=None, rot=0, near=None, note=""):
    fp, mpn, lcsc = CAP[val]
    if x is None:
        auto(ref, fp, val, mpn, lcsc, side, near, {"1": a, "2": b}, note)
    else:
        part(ref, fp, val, mpn, lcsc, side, x, y, rot, {"1": a, "2": b}, note)


def define_parts():
    balls = fpga_ball_nets()
    # ---------------- FPGA ----------------
    part("U1", "BGA-484_23.0x23.0mm_Layout22x22_P1.0mm", "5CEBA5F23C8N", "5CEBA5F23C8N", "C1550659", "T",
         *BGA_C, 0, balls, "Cyclone V E 29K ALMs (pin-compatible 5CEBA7F23C8N). LCSC C1550659 (low stock: check before ordering, else Global Sourcing / consign)")

    # ---------------- SDRAM x2 (shared bus, CS split by U5) ----------------
    sd = {"1": "+3V3", "14": "+3V3", "27": "+3V3", "3": "+3V3", "9": "+3V3", "43": "+3V3", "49": "+3V3",
          "28": "GND", "41": "GND", "54": "GND", "6": "GND", "12": "GND", "46": "GND", "52": "GND",
          "16": "SDRAM_WE_N", "17": "SDRAM_CAS_N", "18": "SDRAM_RAS_N", "20": "SDRAM_BA0", "21": "SDRAM_BA1",
          "37": "SDRAM_CKE", "38": "SDRAM_CLK",
          "15": "SDRAM_A11", "39": "SDRAM_A12"}          # DQML/DQMH share A11/A12 (m2_sdram DUAL=1)
    for pin, a in zip(["23", "24", "25", "26", "29", "30", "31", "32", "33", "34", "22", "35", "36"], range(13)):
        sd[pin] = f"SDRAM_A{a}"
    for pin, d in zip(["2", "4", "5", "7", "8", "10", "11", "13", "42", "44", "45", "47", "48", "50", "51", "53"], range(16)):
        sd[pin] = f"SDRAM_DQ{d}"
    tsop = "TSOP-II-54_22.2x10.16mm_P0.8mm"
    part("U2", tsop, "IS42S16320F-6TL", "IS42S16320F-6TL", "C17672183", "T", 117.3, 107.6, 90,
         {**sd, "19": "SDRAM_CS_N"}, "64 MB SDR SDRAM chip 0 (alt AS4C32M16SB-7TCN). LCSC C17672183")
    part("U3", tsop, "IS42S16320F-6TL", "IS42S16320F-6TL", "C17672183", "T", 140.7, 107.6, 90,
         {**sd, "19": "SDRAM_CS1_N"}, "64 MB SDR SDRAM chip 1 (CS via U5)")
    part("U5", "SOT-23-5", "SN74LVC1G04DBVR", "SN74LVC1G04DBVR", "C7827", "B", 129.0, 104.5, 0,
         {"2": "SDRAM_CS_N", "3": "GND", "4": "SDRAM_CS1_N", "5": "+3V3"}, "SDRAM chip-1 CS inverter")

    # ---------------- Config flash, oscillator, JTAG ----------------
    part("U4", "SOIC-8_5.3x5.3mm_P1.27mm", "W25Q64JVSSIQ", "W25Q64JVSSIQ", "C179171", "B", 112.5, 137.5, 0,
         {"1": "AS_NCS", "2": "AS_DATA1", "3": "AS_DATA2", "4": "GND", "5": "AS_DATA0", "6": "AS_DCLK",
          "7": "AS_DATA3", "8": "+3V3"}, "64 Mbit ASx4 configuration flash")
    part("Y1", "Oscillator_SMD_Abracon_ASE-4Pin_3.2x2.5mm", "50MHz", "ASE-50.000MHZ-LC-T", "C596955", "T",
         144.5, 132.0, 0, {"1": "+3V3", "2": "GND", "3": "CLK_50M", "4": "+3V3"}, "50 MHz CMOS oscillator -> H13")
    part("J3", "Tag-Connect_TC2050-IDC-NL_2x05_P1.27mm_Vertical", "TC2050-NL", "DNP", "", "B", 117.5, 166.6, 0,
         {"1": "JTAG_TCK", "2": "GND", "3": "JTAG_TDO", "4": "+3V3", "5": "JTAG_TMS", "9": "JTAG_TDI",
          "10": "GND"}, "USB-Blaster 10-pin pogo footprint (DNP)")

    # ---------------- MicroSD ----------------
    part("J1", "microSD_HC_Hirose_DM3D-SF", "DM3D-SF", "DM3D-SF", "C719027", "B", 107.35, 109.0, 90,
         {"1": "SD_DAT2", "2": "SD_DAT3", "3": "SD_CMD", "4": "+3V3", "5": "SD_CLK", "6": "GND",
          "7": "SD_DAT0", "8": "SD_DAT1", "SH": "GND"}, "MicroSD (SPI mode) boot slot, left edge")

    # ---------------- Pocket edge + level translators ----------------
    part("J5", "Pocket_Cart_Edge_32P_P1.5mm", "POCKET_EDGE", "PCB edge fingers", "", "T", 128.75, 172.55, 0,
         {**{str(EDGE_OF[s]): edge(s) for s in EDGE_OF}, "1": "VCART", "32": "GND"},
         "32 gold fingers (ENIG + 30deg bevel)")
    p8 = "TSSOP-24_4.4x7.8mm_P0.65mm"
    t_in = {"1": "VCART", "2": "VCART", "11": "GND", "12": "GND", "13": "GND", "22": "GND",
            "23": "+3V3", "24": "+3V3", "8": "GND", "9": "GND", "10": "GND"}
    for i, s in enumerate(BANK0_IN):
        t_in[str(3 + i)] = edge(s)
        t_in[str(21 - i)] = tb(s)
    part("U14", p8, "SN74LVC8T245PWR", "SN74LVC8T245PWR", "C27643", "T", 121.0, 152.0, 90, t_in,
         "Pocket->cart inputs (CLK/DIR/VSYNC/RST/READY), A=cart VCC (3.3/5 V)")
    for ref, x in ((15, 130.3), (16, 139.6), (17, 148.9)):
        t = {"1": "VCART", "2": edge("cart_bank0[6]"), "11": "GND", "12": "GND", "13": "GND", "22": "GND",
             "23": "+3V3", "24": "+3V3"}
        for i, s in enumerate(BIDIR[ref]):
            t[str(3 + i)] = edge(s)
            t[str(21 - i)] = tb(s)
        part(f"U{ref}", p8, "SN74LVC8T245PWR", "SN74LVC8T245PWR", "C27643", "T", x, 152.0, 90, t,
             "bidirectional bus bank, DIR = Pocket BUS_DIR (pin 3)")
    part("U18", "SOT-23-6", "SN74LVC1T45DBVR", "SN74LVC1T45DBVR", "C7843", "T", 153.0, 159.0, 0,
         {"1": "VCART", "2": "GND", "3": edge("cart_pin31"), "4": tb("cart_pin31"), "5": "GND", "6": "+3V3"},
         "CART_VALID cart->Pocket")
    # 33R series arrays between translator B side and FPGA
    for k in range(8):
        pads = {}
        for ch in range(4):
            idx = 4 * k + ch
            if idx < len(BUS_ORDER):
                s = BUS_ORDER[idx]
                pads[str(1 + ch)] = tb(s)
                pads[str(8 - ch)] = sig_net(s)
        part(f"RN{k + 1}", "R_Array_Concave_4x0402", "33R x4", *RES["33R"], "B", 0, 0, 0, pads, "bus series damping")

    # ---------------- Power input / charger ----------------
    part("U7", "SOT-23-6", "TPS2552DBVR", "TPS2552DBVR", "C46506", "T", 104.3, 159.5, 0,
         {"1": "VCART", "2": "GND", "3": "GND", "5": "EF_ILIM", "6": "VSLOT"}, "Pocket slot eFuse")
    part("U6", "SOT-583-8", "TPS2116DRLR", "TPS2116DRLR", "C3235557", "T", 108.8, 159.5, 0,
         {"1": "GND", "2": "VIN_MUX", "3": "VBUS_USB", "4": "MUX_PR1", "5": "VBUS_USB", "6": "VSLOT",
          "7": "VIN_MUX", "8": "CHG_EN1"}, "priority mux: USB-C first, then Pocket slot")
    part("U12", "VQFN-16-1EP_3x3mm_P0.5mm_EP1.68x1.68mm", "BQ24075RGTR", "BQ24075RGTR", "C15464", "T", 106.5, 153.0, 0,
         {"1": "BAT_NTC", "2": "VBAT", "3": "VBAT", "4": "GND", "5": "GND", "6": "CHG_EN1", "7": "PGOOD_N",
          "8": "GND", "9": "CHG_N", "10": "VSYS", "11": "VSYS", "12": "BQ_ILIM", "13": "VIN_MUX",
          "14": "BQ_TMR", "15": "PGOOD_N", "16": "BQ_ISET", "17": "GND"},
         "LiPo charger + power path. USB100 (slot) / USB500 (USB-C) via EN1")
    # The 505068 lead plugs in directly. The opening faces the upper board edge; pad 1 = +, pad 2 = -.
    part("J4", "JST_PH_S2B-PH-SM4-TB_1x02-1MP_P2.00mm_Horizontal", "BAT", "S2B-PH-SM4-TB(LF)(SN)", "C295747", "T",
         149.0, 121.2, 180, {"1": "VBAT", "2": "GND", "MP": "GND"}, "1S LiPo 505068, JST PH 2.0 2P: 1 = VBAT (+), 2 = GND (-)")
    part("RT1", R0402, "10k NTC", "NCP15XH103F03RC", "C77130", "T", 143.2, 121.0, 90,
         {"1": "BAT_NTC", "2": "GND"}, "BQ24075 TS: 10k B3380 NTC beside J4 (board temperature, not the cell surface)")
    part("Q1", "SOT-23", "2N7002", "2N7002", "C8545", "T", 112.8, 147.0, 0,
         {"1": "CHG_N", "2": "GND", "3": "LED_G_K"}, "green 'charged' LED driver")
    part("D5", "LED_0603_1608Metric", "RED", "KT-0603R", "C2286", "T", 155.4, 115.9, 0,
         {"1": "CHG_N", "2": "LED_R_A"}, "red = charging")
    part("D6", "LED_0603_1608Metric", "GREEN", "KT-0603G", "C12624", "T", 155.4, 114.0, 0,
         {"1": "LED_G_K", "2": "LED_G_A"}, "green = charge complete (input present)")
    part("J2", "USB_C_Receptacle_GCT_USB4125-xx-x_6P_TopMnt_Horizontal", "USB-C", "USB4125-GF-A", "C3151650", "T",
         154.1, 131.8, 90, {"A9": "VBUS_USB", "B9": "VBUS_USB", "A12": "GND", "B12": "GND", "SH": "GND",
                            "A5": "USB_CC1", "B5": "USB_CC2"}, "power-only USB-C (charging)")

    # ---------------- Regulators ----------------
    part("U8", "SOT-23-5", "TLV62569DBVR", "TLV62569DBVR", "C141836", "T", 103.2, 118.5, 0,
         {"1": "VSYS", "2": "GND", "3": "SW_1V1", "4": "VSYS", "5": "FB_1V1"}, "1.1 V VCCINT buck")
    part("L1", "L_1008_2520Metric", "2.2uH", "DFE252012F-2R2M=P2", "C576403", "T", 107.3, 118.5, 90,
         {"1": "SW_1V1", "2": "+1V1"})
    part("U9", "SOT-23-5", "TLV62569DBVR", "TLV62569DBVR", "C141836", "T", 103.2, 125.0, 0,
         {"1": "VSYS", "2": "GND", "3": "SW_2V5", "4": "VSYS", "5": "FB_2V5"}, "2.5 V VCCAUX/VCCA_FPLL buck")
    part("L2", "L_1008_2520Metric", "2.2uH", "DFE252012F-2R2M=P2", "C576403", "T", 107.3, 125.0, 90,
         {"1": "SW_2V5", "2": "+2V5"})
    part("FB1", "L_0603_1608Metric", "600R@100MHz", "BLM18AG601SN1D", "C19330", "T", 113.8, 121.5, 90,
         {"1": "+2V5", "2": "+2V5_PLL"}, "VCCA_FPLL filter")
    part("FB2", "L_0603_1608Metric", "600R@100MHz", "BLM18AG601SN1D", "C19330", "T", 113.8, 125.5, 90,
         {"1": "+2V5", "2": "+2V5_AUX"}, "VCCAUX/VCCBAT filter")
    part("U10", "VSON-10-1EP_3x3mm_P0.5mm_EP1.65x2.4mm", "TPS63001DRCR", "TPS63001DRCR", "C28060", "T", 103.8, 131.8, 0,
         {"1": "+3V3", "2": "SW2_3V3", "3": "GND", "4": "SW1_3V3", "5": "VSYS", "6": "VSYS", "7": "VSYS",
          "8": "VSYS", "9": "GND", "10": "+3V3", "11": "GND"}, "3.3 V buck-boost (works down to 1.8 V in)")
    part("L3", "L_1008_2520Metric", "2.2uH", "DFE252012F-2R2M=P2", "C576403", "T", 108.0, 131.8, 90,
         {"1": "SW1_3V3", "2": "SW2_3V3"})
    part("U11", "SOT-23-6", "TPS3808G01DBVT", "TPS3808G01DBVT", "C702161", "T", 143.8, 126.8, 0,
         {"1": "RESET_N", "2": "GND", "3": "MR_N", "5": "SENSE_1V1", "6": "+3V3"},
         "reset supervisor: 1.1 V rail + button -> nCONFIG/ext_rst_n")
    part("SW1", "SW_SPST_EVQP7A", "RESET", "EVQ-P7A01P", "C79167", "T", 155.4, 120.3, 90,
         {"1": "MR_N", "2": "GND"}, "side reset button (right edge)")

    # status LEDs (FPGA) along the top edge between the SDRAMs is full -> right column
    for i in range(4):
        auto(f"D{i + 1}", "LED_0603_1608Metric", "GREEN", "KT-0603G", "C12624", "T", ("U1", ["B5", "B6", "B7", "A7"][i]),
             {"1": "GND", "2": f"LED_A{i}"}, ["PLL lock", "SDRAM ready", "CPU active", "bus TX"][i])

    # ---------------- Passives (auto-placed near their target pad) ----------------
    R("R1", "2k", "RREF", "GND", side="B", near=("U1", "A1"), note="RREF")
    R("R2", "5.1k", "USB_CC1", "GND", near=("J2", "A5"), note="USB-C Rd")
    R("R3", "5.1k", "USB_CC2", "GND", near=("J2", "B5"), note="USB-C Rd")
    R("R4", "150k", "EF_ILIM", "GND", near=("U7", "5"), note="TPS2552 limit ~180 mA")
    R("R5", "100k", edge("cart_pin31"), "GND", near=("U18", "3"), note="CART_VALID pull-down")
    R("R6", "10k", "RESET_N", "+3V3", near=("U11", "1"), note="nCONFIG pull-up")
    R("R7", "10k", "NSTATUS", "+3V3", side="B", near=("U1", "H5"), note="nSTATUS pull-up")
    R("R8", "10k", "CONF_DONE", "+3V3", side="B", near=("U1", "K6"), note="CONF_DONE pull-up")
    R("R9", "10k", "JTAG_TMS", "+3V3", side="B", near=("U1", "P5"), note="TMS pull-up")
    R("R10", "10k", "JTAG_TDI", "+3V3", side="B", near=("U1", "W5"), note="TDI pull-up")
    R("R11", "1k", "JTAG_TCK", "GND", side="B", near=("U1", "V5"), note="TCK pull-down")
    R("R12", "10k", "CART_BANK0_4", "GND", side="B", near=("U1", "T12"), note="SOFT_RST_N pull-down")
    R("R13", "47k", "SD_CMD", "+3V3", side="B", near=("J1", "3"), note="SD pull-up")
    R("R14", "47k", "SD_DAT0", "+3V3", side="B", near=("J1", "7"), note="SD pull-up")
    R("R15", "47k", "SD_DAT1", "+3V3", side="B", near=("J1", "8"), note="SD pull-up")
    R("R16", "47k", "SD_DAT2", "+3V3", side="B", near=("J1", "1"), note="SD pull-up")
    R("R17", "100k", "+1V1", "FB_1V1", near=("U8", "5"), note="1.1 V = 0.6 x (1 + 100/120)")
    R("R18", "120k", "FB_1V1", "GND", near=("U8", "5"))
    R("R19", "316k", "+2V5", "FB_2V5", near=("U9", "5"), note="2.5 V = 0.6 x (1 + 316/100)")
    R("R20", "100k", "FB_2V5", "GND", near=("U9", "5"))
    R("R21", "15k", "+1V1", "SENSE_1V1", near=("U11", "5"), note="reset below 1.01 V")
    R("R22", "10k", "SENSE_1V1", "GND", near=("U11", "5"))
    for i, ball in enumerate(["B5", "B6", "B7", "A7"]):
        R(f"R{23 + i}", "1k", f"LED_S{i}", f"LED_A{i}", near=(f"D{i + 1}", "2"), note="status LED")
    R("R27", "1.5k", "BQ_ISET", "GND", near=("U12", "16"), note="ICHG = 890/1.5k = 593 mA before USB and load limits")
    R("R28", "3.24k", "BQ_ILIM", "GND", near=("U12", "12"), note="ILIM (required, unused in USB100/500)")
    R("R29", "30.1k", "VBUS_USB", "MUX_PR1", near=("U6", "4"), note="USB-C select above 4.0 V")
    R("R30", "10k", "MUX_PR1", "GND", near=("U6", "4"))
    R("R31", "100k", "CHG_EN1", "VIN_MUX", near=("U6", "8"), note="ST pull-up -> EN1 (USB500 on USB-C)")
    R("R32", "100k", "PGOOD_N", "VBAT", near=("U12", "15"), note="SYSOFF: off when no input")
    R("R33", "100k", "CHG_N", "VSYS", near=("Q1", "1"), note="Q1 gate pull-up")
    R("R34", "1.5k", "VSYS", "LED_R_A", x=152.75, y=114.9, rot=90, note="red LED ~2 mA")
    R("R35", "1.5k", "VSYS", "LED_G_A", x=152.75, y=112.9, rot=90, note="green LED ~1.3 mA")

    # decoupling
    n = 1
    nets = fpga_ball_nets()
    fpga_caps = []
    for pnet, cnt in (("+1V1", 12), ("+3V3", 12), ("+2V5_AUX", 3), ("+2V5_PLL", 3)):
        bl = sorted((b for b, nn in nets.items() if nn == pnet), key=lambda b: ball_xy(b)[::-1])
        fpga_caps += [(pnet, bl[int(i * len(bl) / cnt)]) for i in range(cnt)]
    for net, ball in fpga_caps:
        assert nets.get(ball) == net, (ball, nets.get(ball), net)
        C(f"C{n}", "100nF", net, side="B", near=("U1", ball))
        n += 1
    for u in ("U2", "U3"):
        for pin in ("1", "3", "9", "14", "27", "43"):
            C(f"C{n}", "100nF", "+3V3", side="B", near=(u, pin))
            n += 1
    for near in (("U4", "8"), ("U5", "5"), ("Y1", "4"), ("U11", "6"), ("U14", "1"), ("U14", "24"), ("U15", "1"),
                 ("U15", "24"), ("U16", "1"), ("U16", "24"), ("U17", "1"), ("U17", "24"), ("U18", "1"), ("U18", "6")):
        net = "VCART" if near[1] == "1" and near[0].startswith("U1") and near[0] != "U11" else "+3V3"
        side = "B" if near[0] in ("U4", "U5") else "T"
        C(f"C{n}", "100nF", net, side=side, near=near)
        n += 1
    big = [("10uF", "VSYS", ("U8", "4")), ("10uF", "+1V1", ("L1", "2")), ("10uF", "+1V1", ("L1", "2")),
           ("10uF", "VSYS", ("U9", "4")), ("10uF", "+2V5", ("L2", "2")), ("10uF", "+2V5", ("L2", "2")),
           ("10uF", "VSYS", ("U10", "5")), ("10uF", "+3V3", ("U10", "1")), ("10uF", "+3V3", ("U10", "1")),
           ("10uF", "VIN_MUX", ("U12", "13")), ("10uF", "VCART", ("U7", "1")), ("10uF", "VSLOT", ("U7", "6")),
           ("10uF", "VBUS_USB", ("U6", "3")), ("10uF", "+2V5_PLL", ("FB1", "2")), ("10uF", "+2V5_AUX", ("FB2", "2")),
           ("22uF", "VSYS", ("U12", "10")), ("22uF", "VBAT", ("U12", "2")), ("22uF", "+1V1", ("U1", "J10")),
           ("22uF", "+3V3", ("U1", "A6"))]
    for val, net, near in big:
        side = "B" if near[0] == "U1" else "T"
        C(f"C{n}", val, net, side=side, near=near)
        n += 1


# --------------------------------------------------------------------------------------
# Footprint library helpers
# --------------------------------------------------------------------------------------
def make_edge_footprint():
    fp = pcbnew.FOOTPRINT(None)
    fp.SetFPID(pcbnew.LIB_ID("replicant", "Pocket_Cart_Edge_32P_P1.5mm"))
    fp.SetAttributes(pcbnew.FP_EXCLUDE_FROM_POS_FILES | pcbnew.FP_EXCLUDE_FROM_BOM)
    lset = pcbnew.LSET()
    lset.AddLayer(pcbnew.F_Cu)
    lset.AddLayer(pcbnew.F_Mask)
    for i in range(32):
        p = pcbnew.PAD(fp)
        p.SetNumber(str(i + 1))
        p.SetShape(pcbnew.PAD_SHAPE_RECT)
        p.SetAttribute(pcbnew.PAD_ATTRIB_SMD)
        p.SetLayerSet(lset)
        p.SetSize(V(1.0, 6.3))
        p.SetPosition(V((i - 15.5) * 1.5, 0))
        fp.Add(p)
    fp.Reference().SetText("J5")
    fp.Value().SetText("POCKET_EDGE")
    pcbnew.FootprintSave(str(LIB), fp)


def load_fp(name):
    if name == "Pocket_Cart_Edge_32P_P1.5mm" and not (LIB / f"{name}.kicad_mod").exists():
        make_edge_footprint()
    if name not in _FP_CACHE:
        fp = pcbnew.FootprintLoad(str(LIB), name)
        assert fp is not None, name
        fp.SetFPID(pcbnew.LIB_ID("replicant", name))
        _FP_CACHE[name] = fp
    return pcbnew.Cast_to_FOOTPRINT(_FP_CACHE[name].Duplicate(False))


_FP_CACHE = {}


# --------------------------------------------------------------------------------------
# Geometry helpers
# --------------------------------------------------------------------------------------
def courtyard(fp):
    lay = pcbnew.B_CrtYd if fp.IsFlipped() else pcbnew.F_CrtYd
    xs, ys = [], []
    for g in fp.GraphicalItems():
        if g.GetLayer() == lay:
            b = g.GetBoundingBox()
            xs += [b.GetLeft(), b.GetRight()]
            ys += [b.GetTop(), b.GetBottom()]
    if not xs:
        b = fp.GetBoundingBox(False, False)
        xs, ys = [b.GetLeft(), b.GetRight()], [b.GetTop(), b.GetBottom()]
    return (pcbnew.ToMM(min(xs)), pcbnew.ToMM(min(ys)), pcbnew.ToMM(max(xs)), pcbnew.ToMM(max(ys)))


def overlap(a, b, gap=0.0):
    return not (a[2] + gap <= b[0] or b[2] + gap <= a[0] or a[3] + gap <= b[1] or b[3] + gap <= a[1])


def inside_board(r, margin=0.3):
    x0, y0, x1, y1 = r
    if x0 < 100 + margin or x1 > 157.5 - margin or y0 < 100 + margin:
        return False
    if y1 <= 164 - margin:
        return True
    # tongue: keep clear of the finger area (pads start at y=169.4)
    return x0 >= 102.75 + margin and x1 <= 154.75 - margin and y1 <= 169.0


def edge_dist(r):
    """Smallest distance between an axis-aligned box and the (axis-aligned) board outline."""
    best = 1e9
    for (ax, ay), (bx, by) in zip(OUTLINE, OUTLINE[1:] + OUTLINE[:1]):
        x0, x1 = sorted((ax, bx))
        y0, y1 = sorted((ay, by))
        dx = max(x0 - r[2], 0, r[0] - x1)
        dy = max(y0 - r[3], 0, r[1] - y1)
        best = min(best, math.hypot(dx, dy))
    return best


def ball_xy(ball):
    m = re.fullmatch(r"([A-Z]+)(\d+)", ball)
    r = BGA_ROWS.index(m.group(1))
    c = int(m.group(2)) - 1
    return BGA_C[0] - 10.5 + c, BGA_C[1] - 10.5 + r


def stitch_power_vias(board, island):
    """Drop a via next to every SMD pad of GND / +3V3 / +1V1 so it reaches its inner plane directly
    (In1 = GND, In4 = +3V3 with a +1V1 island under the FPGA core)."""
    VD, VH, CLR = 0.40, 0.20, 0.16
    pads, owner = [], []
    for fp in board.GetFootprints():
        for p in fp.Pads():
            pads.append(p)
            owner.append(fp.GetReference())
    pad_geo = []
    for p in pads:
        bb = p.GetBoundingBox()
        pad_geo.append((pcbnew.ToMM(bb.GetLeft()), pcbnew.ToMM(bb.GetTop()), pcbnew.ToMM(bb.GetRight()),
                        pcbnew.ToMM(bb.GetBottom()), p.GetNetname(), p.IsOnLayer(pcbnew.F_Cu), p.IsOnLayer(pcbnew.B_Cu)))
    vias = [(pcbnew.ToMM(v.GetPosition().x), pcbnew.ToMM(v.GetPosition().y), v.GetNetname())
            for v in board.GetTracks() if isinstance(v, pcbnew.PCB_VIA)]
    segs = [(pcbnew.ToMM(t.GetStart().x), pcbnew.ToMM(t.GetStart().y), pcbnew.ToMM(t.GetEnd().x),
             pcbnew.ToMM(t.GetEnd().y), pcbnew.ToMM(t.GetWidth()), t.GetNetname(), t.GetLayer())
            for t in board.GetTracks() if not isinstance(t, pcbnew.PCB_VIA)]

    def rect_dist(x, y, r):
        dx = max(r[0] - x, 0, x - r[2])
        dy = max(r[1] - y, 0, y - r[3])
        return math.hypot(dx, dy)

    def seg_dist(px, py, s):
        x0, y0, x1, y1 = s[:4]
        L2 = (x1 - x0) ** 2 + (y1 - y0) ** 2
        t = 0 if L2 == 0 else max(0, min(1, ((px - x0) * (x1 - x0) + (py - y0) * (y1 - y0)) / L2))
        return math.hypot(px - (x0 + t * (x1 - x0)), py - (y0 + t * (y1 - y0)))

    def in_island(x, y):
        return island[0] < x < island[2] and island[1] < y < island[3]

    keepouts = []
    for fp in board.GetFootprints():
        for z in fp.Zones():
            if z.GetIsRuleArea() and z.GetDoNotAllowVias():
                bb = z.GetBoundingBox()
                keepouts.append((pcbnew.ToMM(bb.GetLeft()) - 0.3, pcbnew.ToMM(bb.GetTop()) - 0.3,
                                 pcbnew.ToMM(bb.GetRight()) + 0.3, pcbnew.ToMM(bb.GetBottom()) + 0.3))

    def via_ok(x, y, net):
        if not inside_board((x - 0.3, y - 0.3, x + 0.3, y + 0.3), 0.35):
            return False
        if any(overlap((x - 0.2, y - 0.2, x + 0.2, y + 0.2), k) for k in keepouts):
            return False
        for r in pad_geo:
            if r[4] != net and rect_dist(x, y, r) < VD / 2 + CLR:
                return False
            if r[4] == net and rect_dist(x, y, r) < 0.05:     # never via-in-pad (no filled vias)
                return False
        for vx, vy, vn in vias:
            if math.hypot(x - vx, y - vy) < VD + CLR + (0 if vn == net else 0.02):
                return False
        for sg in segs:
            if sg[5] != net and seg_dist(x, y, sg) < VD / 2 + sg[4] / 2 + CLR:
                return False
        return True

    def stub_ok(x0, y0, x1, y1, w, net, layer_is_top, own):
        lay = pcbnew.F_Cu if layer_is_top else pcbnew.B_Cu
        n = max(2, int(math.hypot(x1 - x0, y1 - y0) / 0.05))
        for i in range(n + 1):
            x, y = x0 + (x1 - x0) * i / n, y0 + (y1 - y0) * i / n
            for r in pad_geo:
                if r is own or r[4] == net:
                    continue
                if (r[5] if layer_is_top else r[6]) and rect_dist(x, y, r) < w / 2 + CLR:
                    return False
            for vx, vy, vn in vias:
                if vn != net and math.hypot(x - vx, y - vy) < VD / 2 + w / 2 + CLR:
                    return False
            for sg in segs:
                if sg[5] != net and sg[6] == lay and seg_dist(x, y, sg) < sg[4] / 2 + w / 2 + CLR:
                    return False
        return True

    def add_track(p, cx, cy, x, y, w, top):
        t = pcbnew.PCB_TRACK(board)
        t.SetStart(V(cx, cy))
        t.SetEnd(V(x, y))
        t.SetWidth(MM(w))
        t.SetLayer(pcbnew.F_Cu if top else pcbnew.B_Cu)
        t.SetNet(p.GetNet())
        board.Add(t)
        segs.append((cx, cy, x, y, w, p.GetNetname(), pcbnew.F_Cu if top else pcbnew.B_Cu))

    added = 0
    for p, geo, ref in zip(pads, pad_geo, owner):
        net = p.GetNetname()
        if net not in ("GND", "+3V3", "+1V1") or ref in ("U1", "J5"):
            continue
        if p.GetAttribute() not in (pcbnew.PAD_ATTRIB_SMD,):
            continue
        cx, cy = pcbnew.ToMM(p.GetPosition().x), pcbnew.ToMM(p.GetPosition().y)
        top = p.IsOnLayer(pcbnew.F_Cu)
        hw, hh = (geo[2] - geo[0]) / 2, (geo[3] - geo[1]) / 2
        w = 0.25 if net != "+1V1" else 0.2
        # 1) reuse a nearby via of the same net (BGA fan-out vias next to the decoupling caps)
        near = sorted((math.hypot(vx - cx, vy - cy), vx, vy) for vx, vy, vn in vias if vn == net)
        done = False
        for dist, vx, vy in near:
            if dist > 1.6:
                break
            if stub_ok(cx, cy, vx, vy, 0.2, net, top, geo):
                add_track(p, cx, cy, vx, vy, 0.2, top)
                added += 1
                done = True
                break
        if done:
            continue
        for d in (0.30, 0.45, 0.6, 0.8, 1.0, 1.3):
            for ang in range(0, 360, 15):
                a = math.radians(ang)
                ux, uy = math.cos(a), math.sin(a)
                # distance from centre to the pad boundary along (ux, uy), then out by d
                tb = min(hw / abs(ux) if abs(ux) > 1e-6 else 1e9, hh / abs(uy) if abs(uy) > 1e-6 else 1e9)
                x, y = round((cx + ux * (tb + d)) / 0.01) * 0.01, round((cy + uy * (tb + d)) / 0.01) * 0.01
                ok_plane = (net == "GND") or (net == "+3V3" and not in_island(x, y)) or (net == "+1V1" and in_island(x, y))
                if not ok_plane or not via_ok(x, y, net):
                    continue
                if not stub_ok(cx, cy, x, y, w, net, top, geo):
                    continue
                add_track(p, cx, cy, x, y, w, top)
                v = pcbnew.PCB_VIA(board)
                v.SetPosition(V(x, y))
                v.SetDrill(MM(VH))
                v.SetWidth(MM(VD))
                v.SetNet(p.GetNet())
                board.Add(v)
                vias.append((x, y, net))
                added += 1
                done = True
                break
            if done:
                break
    return added


# --------------------------------------------------------------------------------------
# Build
# --------------------------------------------------------------------------------------
def build():
    define_parts()
    board = pcbnew.CreateEmptyBoard()
    board.SetCopperLayerCount(6)
    ds = board.GetDesignSettings()
    ds.SetBoardThickness(MM(1.0))
    ds.SetAuxOrigin(V(100.0, 176.0))      # lower-left corner: Gerber/drill/CPL origin

    for a, b in zip(OUTLINE, OUTLINE[1:] + OUTLINE[:1]):
        s = pcbnew.PCB_SHAPE(board)
        s.SetShape(pcbnew.SHAPE_T_SEGMENT)
        s.SetStart(V(*a))
        s.SetEnd(V(*b))
        s.SetLayer(pcbnew.Edge_Cuts)
        s.SetWidth(MM(0.1))
        board.Add(s)

    netcache = {}

    def net(name):
        if name not in netcache:
            n = pcbnew.NETINFO_ITEM(board, name)
            board.Add(n)
            netcache[name] = n
        return netcache[name]

    fps = {}

    def place(p, x, y):
        fp = load_fp(p["fp"])
        fp.SetReference(p["ref"])
        fp.SetValue(p["value"])
        for k, v in (("MPN", p["mpn"]), ("LCSC", p["lcsc"]), ("Note", p["note"])):
            fp.SetField(k, v)
            f = fp.GetField(k)
            if f:
                f.SetVisible(False)
                f.SetLayer(pcbnew.F_Fab)
        fp.Value().SetLayer(pcbnew.F_Fab)
        fp.Reference().SetLayer(pcbnew.F_Fab)
        fp.Reference().SetTextSize(V(0.6, 0.6))
        fp.Reference().SetTextThickness(MM(0.1))
        fp.SetPosition(V(x, y))
        fp.SetOrientationDegrees(p["rot"])
        board.Add(fp)
        if p["side"] == "B":
            fp.Flip(V(x, y), pcbnew.FLIP_DIRECTION_LEFT_RIGHT)
        # Clear the adjacent VCART bypass capacitor while retaining the pin 1 marker.
        if p["ref"] in ("U15", "U16", "U17"):
            for item in fp.GraphicalItems():
                if item.GetLayer() == pcbnew.F_SilkS and item.GetShape() == pcbnew.SHAPE_T_POLY:
                    item.Move(V(-0.55, 0))
        used = set()
        for pad in fp.Pads():
            nm = pad.GetNumber()
            if nm in p["pads"]:
                pad.SetNet(net(p["pads"][nm]))
                used.add(nm)
        missing = set(p["pads"]) - used
        assert not missing, (p["ref"], missing)
        fps[p["ref"]] = fp
        return fp

    # fixed parts (RN arrays positioned on the bottom under the translators)
    for p in PARTS:
        if p["ref"].startswith("RN"):
            k = int(p["ref"][2:]) - 1
            p["x"], p["y"], p["rot"] = 119.5 + 4.6 * k, 146.0, 90
        place(p, p["x"], p["y"])

    # ---- BGA dog-bone fan-out -------------------------------------------------------
    VIA_D, VIA_H = 0.40, 0.20
    vias = []
    u1 = fps["U1"]
    for pad in u1.Pads():
        n = pad.GetNetname()
        if not n:
            continue
        x, y = pcbnew.ToMM(pad.GetPosition().x), pcbnew.ToMM(pad.GetPosition().y)
        dx = 0.5 if x > BGA_C[0] else -0.5
        dy = 0.5 if y > BGA_C[1] else -0.5
        vx, vy = x + dx, y + dy
        t = pcbnew.PCB_TRACK(board)
        t.SetStart(V(x, y))
        t.SetEnd(V(vx, vy))
        t.SetWidth(MM(0.15 if n.startswith(("GND", "+")) else 0.10))
        t.SetLayer(pcbnew.F_Cu)
        t.SetNet(pad.GetNet())
        board.Add(t)
        v = pcbnew.PCB_VIA(board)
        v.SetPosition(V(vx, vy))
        v.SetDrill(MM(VIA_H))
        v.SetWidth(MM(VIA_D))
        v.SetNet(pad.GetNet())
        board.Add(v)
        vias.append((vx, vy))

    # ---- auto placement of passives ------------------------------------------------
    occupied = {"T": [], "B": []}
    for ref, fp in fps.items():
        side = "B" if fp.IsFlipped() else "T"
        occupied[side].append(courtyard(fp))
        if fp.GetAttributes() & 0:  # pragma: no cover
            pass
    # through-hole things block both sides
    for ref, fp in fps.items():
        for pad in fp.Pads():
            if pad.GetAttribute() in (pcbnew.PAD_ATTRIB_NPTH, pcbnew.PAD_ATTRIB_PTH):
                x, y = pcbnew.ToMM(pad.GetPosition().x), pcbnew.ToMM(pad.GetPosition().y)
                r = pcbnew.ToMM(max(pad.GetSize(pcbnew.F_Cu).x, pad.GetSize(pcbnew.F_Cu).y)) / 2 + 0.2
                for s in "TB":
                    occupied[s].append((x - r, y - r, x + r, y + r))
    via_boxes = [(x - 0.3, y - 0.3, x + 0.3, y + 0.3) for x, y in vias]
    occupied["B"] += via_boxes   # vias block bottom-side parts (top side is the BGA itself)

    for a in AUTO:
        ref_fp = fps[a["near"][0]]
        tgt = [p for p in ref_fp.Pads() if p.GetNumber() == a["near"][1]][0]
        tx, ty = pcbnew.ToMM(tgt.GetPosition().x), pcbnew.ToMM(tgt.GetPosition().y)
        if a["near"][0] == "U1" and a["side"] == "B":   # vias under the ball are offset diagonally
            pass
        best = None
        for rad in [i * 0.25 for i in range(0, 120)]:
            steps = max(8, int(rad * 10))
            for k in range(steps):
                ang = 2 * math.pi * k / steps
                for rot in (0, 90):
                    x = round((tx + rad * math.cos(ang)) / 0.05) * 0.05
                    y = round((ty + rad * math.sin(ang)) / 0.05) * 0.05
                    hw, hh = {R0402: (0.93, 0.47), C0402: (0.93, 0.47), C0603: (1.48, 0.73),
                              C0805: (1.7, 0.98), "LED_0603_1608Metric": (1.48, 0.73)}[a["fp"]]
                    if rot == 90:
                        hw, hh = hh, hw
                    r = (x - hw, y - hh, x + hw, y + hh)
                    if not inside_board(r):
                        continue
                    if any(overlap(r, o, 0.05) for o in occupied[a["side"]]):
                        continue
                    best = (x, y, rot, r)
                    break
                if best:
                    break
            if best:
                break
        assert best, a["ref"]
        x, y, rot, r = best
        occupied[a["side"]].append(r)
        p = dict(a, x=x, y=y, rot=rot)
        place(p, x, y)

    # ---- plane stitching vias for every GND / +3V3 / +1V1 pad -------------------------
    x0, y0 = ball_xy("H3")
    x1, y1 = ball_xy("P16")
    island = (x0 - 0.75, y0 - 0.75, x1 + 0.75, y1 + 0.75)
    print(f"[..] {stitch_power_vias(board, island)} plane stitching vias")

    # ---- zones ---------------------------------------------------------------------
    def zone(layer, netname, pts, prio=0, clearance=0.2, minw=0.2):
        z = pcbnew.ZONE(board)
        z.SetLayer(layer)
        z.SetNet(net(netname))
        ol = z.Outline()
        ol.NewOutline()
        for x, y in pts:
            ol.Append(MM(x), MM(y))
        z.SetAssignedPriority(prio)
        z.SetLocalClearance(MM(clearance))
        z.SetMinThickness(MM(minw))
        z.SetPadConnection(pcbnew.ZONE_CONNECTION_THERMAL)
        z.SetThermalReliefGap(MM(0.2))
        z.SetThermalReliefSpokeWidth(MM(0.25))
        z.SetIslandRemovalMode(pcbnew.ISLAND_REMOVAL_MODE_ALWAYS)
        board.Add(z)
        return z

    body = [(100.2, 100.2), (157.3, 100.2), (157.3, 163.8), (154.55, 163.8), (154.55, 168.8),
            (102.95, 168.8), (102.95, 163.8), (100.2, 163.8)]
    zone(pcbnew.In1_Cu, "GND", body, clearance=0.15, minw=0.15)
    zone(pcbnew.In4_Cu, "+3V3", body, prio=0, clearance=0.15, minw=0.15)
    # 1.1 V island under the FPGA core balls (rows H..P, cols 3..16)
    x0, y0 = ball_xy("H3")
    x1, y1 = ball_xy("P16")
    zone(pcbnew.In4_Cu, "+1V1", [(x0 - 0.75, y0 - 0.75), (x1 + 0.75, y0 - 0.75), (x1 + 0.75, y1 + 0.75),
                                 (x0 - 0.75, y1 + 0.75)], prio=1, clearance=0.15, minw=0.15)
    zone(pcbnew.F_Cu, "GND", body, prio=0, clearance=0.2)
    zone(pcbnew.B_Cu, "GND", body, prio=0, clearance=0.2)

    # 0.25 mm copper keep-out strips along every board edge (Freerouting ignores the edge-clearance rule)
    ls = pcbnew.LSET.AllCuMask()
    for (ax, ay), (bx, by) in zip(OUTLINE, OUTLINE[1:] + OUTLINE[:1]):
        k = pcbnew.ZONE(board)
        k.SetIsRuleArea(True)
        k.SetDoNotAllowTracks(True)
        k.SetDoNotAllowVias(True)
        k.SetDoNotAllowZoneFills(False)
        k.SetDoNotAllowPads(False)
        k.SetDoNotAllowFootprints(False)
        k.SetLayerSet(ls)
        w = 0.25
        x0, x1 = sorted((ax, bx))
        y0, y1 = sorted((ay, by))
        ol = k.Outline()
        ol.NewOutline()
        for x, y in ((x0 - w, y0 - w), (x1 + w, y0 - w), (x1 + w, y1 + w), (x0 - w, y1 + w)):
            ol.Append(MM(x), MM(y))
        board.Add(k)

    # Rev D local placement after the deterministic Rev C fan-out used by the SES.
    fps["C66"].SetPosition(V(109.32, 149.9))
    R("R36", "68k", "BQ_TMR", "GND", x=107.36, y=149.81, rot=90,
      note="BQ24075 fast-charge safety timer 9.07 h nominal")
    place(PARTS[-1], PARTS[-1]["x"], PARTS[-1]["y"])

    # unconnected pads must have no net; give every used net to the board
    PCB.parent.mkdir(parents=True, exist_ok=True)
    pcbnew.SaveBoard(str(PCB), board)
    write_project()
    print(f"[OK] {PCB.name}: {len(fps)} footprints, {len(netcache)} nets, {len(vias)} fan-out vias")
    return board


DRU = """(version 1)
(rule "pads_with_own_plane_via"
  (condition "A.Type == 'Pad' && A.NetName == 'GND'")
  (constraint min_resolved_spokes 1))
"""


def write_project():
    import json
    pro = PROJ / "replicant_card.kicad_pro"
    power_big = ["VSYS", "VBAT", "VIN_MUX", "VBUS_USB", "VSLOT", "VCART", "SW_*", "SW1_*", "SW2_*", "+2V5"]
    power_small = ["+1V1", "+2V5_AUX", "+2V5_PLL", "+3V3", "GND"]
    data = {
        "board": {
            "design_settings": {
                "defaults": {"board_outline_line_width": 0.1, "copper_line_width": 0.1},
                "rules": {
                    "min_clearance": 0.09, "min_track_width": 0.09, "min_via_annular_width": 0.1,
                    "min_via_diameter": 0.35, "min_through_hole_diameter": 0.2, "min_hole_clearance": 0.2,
                    "min_hole_to_hole": 0.25, "min_copper_edge_clearance": 0.2, "min_silk_clearance": 0.0,
                    "solder_mask_to_copper_clearance": 0.0,
                },
                "rule_severities": {"lib_footprint_issues": "ignore", "lib_footprint_mismatch": "ignore",
                                    "silk_overlap": "warning", "silk_over_copper": "warning",
                                    "silk_edge_clearance": "warning", "text_height": "warning",
                                    "text_thickness": "warning", "footprint_type_mismatch": "ignore"},
                "track_widths": [0.0, 0.1, 0.25, 0.5],
                "via_dimensions": [{"diameter": 0.0, "drill": 0.0}, {"diameter": 0.4, "drill": 0.2},
                                   {"diameter": 0.6, "drill": 0.3}],
            },
        },
        "meta": {"filename": "replicant_card.kicad_pro", "version": 3},
        "net_settings": {
            "classes": [
                {"name": "Default", "clearance": 0.1, "track_width": 0.1, "via_diameter": 0.4, "via_drill": 0.2,
                 "microvia_diameter": 0.3, "microvia_drill": 0.1, "diff_pair_width": 0.1, "diff_pair_gap": 0.15,
                 "wire_width": 6, "bus_width": 12, "line_style": 0, "pcb_color": "rgba(0, 0, 0, 0.000)",
                 "schematic_color": "rgba(0, 0, 0, 0.000)", "priority": 2147483647},
                {"name": "PWR_HI", "clearance": 0.12, "track_width": 0.3, "via_diameter": 0.6, "via_drill": 0.3,
                 "microvia_diameter": 0.3, "microvia_drill": 0.1, "diff_pair_width": 0.1, "diff_pair_gap": 0.15,
                 "wire_width": 6, "bus_width": 12, "line_style": 0, "pcb_color": "rgba(0, 0, 0, 0.000)",
                 "schematic_color": "rgba(0, 0, 0, 0.000)", "priority": 0},
                {"name": "PWR_LO", "clearance": 0.1, "track_width": 0.15, "via_diameter": 0.4, "via_drill": 0.2,
                 "microvia_diameter": 0.3, "microvia_drill": 0.1, "diff_pair_width": 0.1, "diff_pair_gap": 0.15,
                 "wire_width": 6, "bus_width": 12, "line_style": 0, "pcb_color": "rgba(0, 0, 0, 0.000)",
                 "schematic_color": "rgba(0, 0, 0, 0.000)", "priority": 1},
            ],
            "meta": {"version": 4},
            "netclass_assignments": None,
            "netclass_patterns": [{"netclass": "PWR_HI", "pattern": p} for p in power_big]
            + [{"netclass": "PWR_LO", "pattern": p} for p in power_small],
        },
        "pcbnew": {"last_paths": {}},
        "schematic": {},
    }
    pro.write_text(json.dumps(data, indent=2) + "\n")
    pro.with_suffix(".kicad_dru").write_text(DRU)
    (PROJ / "fp-lib-table").write_text(
        '(fp_lib_table\n  (version 7)\n  (lib (name "replicant")(type "KiCad")(uri "${KIPRJMOD}/replicant.pretty")'
        '(options "")(descr "Vendored KiCad footprints + Pocket edge connector"))\n)\n')


def fab():
    """DRC gate, then Gerbers + drills + JLCPCB BOM/CPL + zip into hardware/jlcpcb/."""
    import json
    import shutil
    import zipfile
    FAB.mkdir(parents=True, exist_ok=True)
    rpt = FAB / "drc_report.json"
    subprocess.run(["kicad-cli", "pcb", "drc", "--refill-zones", "--save-board", "--format", "json",
                    "-o", str(rpt), str(PCB)], check=True)
    drc = json.loads(rpt.read_text())
    errs = drc["violations"]
    unconn = drc["unconnected_items"]
    print(f"[DRC] violations={len(errs)} unconnected={len(unconn)}")
    if errs or unconn:
        for v in errs[:20]:
            print("   ", v["type"], v["description"], [i.get("description") for i in v.get("items", [])][:2])
        raise SystemExit("DRC gate failed - not exporting fabrication files")

    gdir = FAB / "gerbers"
    shutil.rmtree(gdir, ignore_errors=True)
    gdir.mkdir()
    layers = "F.Cu,In1.Cu,In2.Cu,In3.Cu,In4.Cu,B.Cu,F.Paste,B.Paste,F.Silkscreen,B.Silkscreen,F.Mask,B.Mask,Edge.Cuts"
    subprocess.run(["kicad-cli", "pcb", "export", "gerbers", "--layers", layers, "--subtract-soldermask",
                    "--no-protel-ext", "--use-drill-file-origin", "-o", str(gdir) + "/", str(PCB)], check=True)
    subprocess.run(["kicad-cli", "pcb", "export", "drill", "--format", "excellon", "--excellon-separate-th",
                    "--excellon-units", "mm", "--drill-origin", "plot", "-o", str(gdir) + "/",
                    str(PCB)], check=True)
    zpath = FAB / f"{BRAND_FILE}_gerbers.zip"
    with zipfile.ZipFile(zpath, "w", zipfile.ZIP_DEFLATED) as z:
        for f in sorted(gdir.iterdir()):
            z.write(f, f.name)

    board = pcbnew.LoadBoard(str(PCB))
    rows, groups = [], {}
    for fp in board.GetFootprints():
        ref = fp.GetReference()
        lcsc = fp.GetFieldText("LCSC") if fp.HasField("LCSC") else ""
        mpn = fp.GetFieldText("MPN") if fp.HasField("MPN") else ""
        if ref in ("J5",) or mpn == "DNP":
            continue
        pos = fp.GetPosition()
        x, y = pcbnew.ToMM(pos.x) - 100.0, 176.0 - pcbnew.ToMM(pos.y)
        side = "Bottom" if fp.IsFlipped() else "Top"
        rows.append([ref, f"{x:.3f}mm", f"{y:.3f}mm", side, f"{fp.GetOrientationDegrees() % 360:.1f}"])
        key = (fp.GetValue(), fp.GetFPID().GetLibItemName().wx_str(), mpn, lcsc)
        groups.setdefault(key, []).append(ref)
    nat = lambda r: (re.sub(r"\d+", "", r), int(re.sub(r"\D", "", r) or 0))  # noqa: E731
    with (FAB / "cpl_jlcpcb.csv").open("w", newline="") as f:
        w = csv.writer(f, lineterminator="\n")
        w.writerow(["Designator", "Mid X", "Mid Y", "Layer", "Rotation"])
        for r in sorted(rows, key=lambda r: nat(r[0])):
            w.writerow(r)
    with (FAB / "bom_jlcpcb.csv").open("w", newline="") as f:
        w = csv.writer(f, lineterminator="\n")
        w.writerow(["Comment", "Designator", "Footprint", "Manufacturer Part", "LCSC Part #", "Qty"])
        for (val, fpn, mpn, lcsc), refs in sorted(groups.items(), key=lambda kv: nat(sorted(kv[1], key=nat)[0])):
            refs = sorted(refs, key=nat)
            w.writerow([val, ",".join(refs), fpn, mpn, lcsc, len(refs)])
    print(f"[OK] {zpath.name}, bom_jlcpcb.csv ({len(groups)} lines), cpl_jlcpcb.csv ({len(rows)} parts)")


RIP_NETS = set(filter(None, os.environ.get("RIP_NETS", "").split(",")))


def export_dsn(out):
    """Specctra DSN for Freerouting with a faithful plane model:
    In1 = GND plane, In4 = +3V3 plane with a keyhole around the +1V1 island, outer GND pours omitted
    (every outer-layer GND pad already has its own plane via). Copper closer than 0.35 mm to the
    board edge is ripped up first so the router redoes it inside the edge keep-out strips."""
    board = pcbnew.LoadBoard(str(PCB))
    ripped = 0
    for t in list(board.GetTracks()):
        bb = t.GetBoundingBox()
        r = (pcbnew.ToMM(bb.GetLeft()), pcbnew.ToMM(bb.GetTop()), pcbnew.ToMM(bb.GetRight()), pcbnew.ToMM(bb.GetBottom()))
        if edge_dist(r) < 0.3 or t.GetNetname() in RIP_NETS:
            board.Remove(t)
            ripped += 1
    pcbnew.ExportSpecctraDSN(board, str(out))
    s = Path(out).read_text()
    for lay in ("In1.Cu", "In4.Cu"):
        s = s.replace(f"(layer {lay}\n      (type signal)", f"(layer {lay}\n      (type power)")
    s = re.sub(r"\s*\(plane GND \(polygon [FB]\.Cu 0 [^)]*\)\)", "", s)
    # keyhole the +3V3 plane around the +1V1 island
    x0, y0 = ball_xy("H3")
    x1, y1 = ball_xy("P16")
    ix0, iy0, ix1, iy1 = x0 - 0.95, y0 - 0.95, x1 + 0.95, y1 + 0.95
    m = re.search(r"\(plane \+3V3 \(polygon In4\.Cu 0 ([^)]*)\)\)", s)
    pts = [float(v) for v in m.group(1).split()]
    pts = list(zip(pts[0::2], pts[1::2]))          # (x um, -y um)
    u = lambda x, y: (x * 1000, -y * 1000)  # noqa: E731
    hole = [u(ix0, 100.2), u(ix0, iy0), u(ix0, iy1), u(ix1, iy1), u(ix1, iy0), u(ix0 + 0.01, iy0), u(ix0 + 0.01, 100.2)]
    # first outline edge runs along the top (y = 100.2) from x=100.2 to x=157.3: splice the keyhole in there
    assert abs(pts[0][1] + 100200) < 1 and abs(pts[1][1] + 100200) < 1
    pts = [pts[0]] + hole[::-1][::-1] + pts[1:]
    poly = " ".join(f"{x:.0f} {y:.0f}" for x, y in pts)
    s = s[:m.start()] + f"(plane +3V3 (polygon In4.Cu 0 {poly}))" + s[m.end():]
    Path(out).write_text(s)
    print(f"[OK] DSN -> {out} ({ripped} edge-violating items ripped up)", flush=True)
    os._exit(0)   # skip pcbnew teardown (removed items can crash the SWIG destructor)


BRAND_SILK = [("REPLICANT CARD  Rev D", 1.3, (137.5, 165.6), pcbnew.F_SilkS),
              ("By DanimanX", 1.0, (137.5, 167.6), pcbnew.F_SilkS),
              ("REPLICANT CARD Rev D - By DanimanX", 0.9, (137.6, 166.6), pcbnew.B_SilkS),
              ("+", 0.8, (151.6, 125.5), pcbnew.F_SilkS),     # J4 pad 1, VBAT
              ("-", 0.8, (146.4, 125.5), pcbnew.F_SilkS)]     # J4 pad 2, GND


def add_branding(board):
    for item in list(board.GetDrawings()):
        if isinstance(item, pcbnew.PCB_TEXT) and item.GetText() in [b[0] for b in BRAND_SILK]:
            board.Remove(item)
    for text, h, (x, y), layer in BRAND_SILK:
        t = pcbnew.PCB_TEXT(board)
        t.SetText(text)
        t.SetLayer(layer)
        t.SetPosition(V(x, y))
        t.SetTextSize(V(h, h))
        t.SetTextThickness(MM(h * 0.15))
        if layer == pcbnew.B_SilkS:
            t.SetMirrored(True)
        board.Add(t)
        bb = t.GetBoundingBox()
        assert pcbnew.ToMM(bb.GetLeft()) > 103.5 and pcbnew.ToMM(bb.GetRight()) < 154.0, f"silk text off board: {text}"
    board.FindFootprintByReference("J5").Reference().SetVisible(False)   # no silkscreen on the gold fingers


def stitch_gnd_grid(board, pitch=2.5, clr=0.2, region=None, area=(101.0, 101.0, 157.0, 168.6), limit=None):
    """GND via stitching on a grid, after routing, wherever a through via clears every other-net object."""
    VD = 0.4
    objs = []   # (kind, geometry, half-width) for every non-GND copper object
    for fp in board.GetFootprints():
        for p in fp.Pads():
            if p.GetNetname() != "GND":
                bb = p.GetBoundingBox()
                objs.append(("r", (pcbnew.ToMM(bb.GetLeft()), pcbnew.ToMM(bb.GetTop()), pcbnew.ToMM(bb.GetRight()),
                                   pcbnew.ToMM(bb.GetBottom()))))
    vias = []
    for t in board.GetTracks():
        if isinstance(t, pcbnew.PCB_VIA):
            vias.append((pcbnew.ToMM(t.GetPosition().x), pcbnew.ToMM(t.GetPosition().y)))
        elif t.GetNetname() != "GND":
            objs.append(("s", (pcbnew.ToMM(t.GetStart().x), pcbnew.ToMM(t.GetStart().y), pcbnew.ToMM(t.GetEnd().x),
                               pcbnew.ToMM(t.GetEnd().y)), pcbnew.ToMM(t.GetWidth()) / 2))
    holes = []
    for fp in board.GetFootprints():
        for p in fp.Pads():
            if p.GetAttribute() in (pcbnew.PAD_ATTRIB_NPTH, pcbnew.PAD_ATTRIB_PTH):
                holes.append((pcbnew.ToMM(p.GetPosition().x), pcbnew.ToMM(p.GetPosition().y)))
    # +1V1 island on In4 is still copper of another net, but the via just gets an antipad there: allowed.

    def clear(x, y):
        for o in objs:
            if o[0] == "r":
                r = o[1]
                d = math.hypot(max(r[0] - x, 0, x - r[2]), max(r[1] - y, 0, y - r[3]))
                if d < VD / 2 + clr:
                    return False
            else:
                x0, y0, x1, y1 = o[1]
                L2 = (x1 - x0) ** 2 + (y1 - y0) ** 2
                t = 0 if L2 == 0 else max(0, min(1, ((x - x0) * (x1 - x0) + (y - y0) * (y1 - y0)) / L2))
                if math.hypot(x - x0 - t * (x1 - x0), y - y0 - t * (y1 - y0)) < VD / 2 + o[2] + clr:
                    return False
        if any(math.hypot(x - vx, y - vy) < VD + clr for vx, vy in vias):
            return False
        if any(math.hypot(x - hx, y - hy) < 1.2 for hx, hy in holes):
            return False
        return True

    keepouts = []
    for fp in board.GetFootprints():
        for z in fp.Zones():
            if z.GetIsRuleArea() and z.GetDoNotAllowVias():
                bb = z.GetBoundingBox()
                keepouts.append((pcbnew.ToMM(bb.GetLeft()) - 0.3, pcbnew.ToMM(bb.GetTop()) - 0.3,
                                 pcbnew.ToMM(bb.GetRight()) + 0.3, pcbnew.ToMM(bb.GetBottom()) + 0.3))
    gnd = board.FindNet("GND")
    n = 0
    y = area[1]
    while y < area[3]:
        x = area[0]
        while x < area[2]:
            if limit is not None and n >= limit:
                return n
            r = (x - 0.2, y - 0.2, x + 0.2, y + 0.2)
            if inside_board(r, 0.6) and (region is None or region(x, y)) and \
                    not any(overlap(r, k) for k in keepouts) and clear(x, y):
                v = pcbnew.PCB_VIA(board)
                v.SetPosition(V(x, y))
                v.SetDrill(MM(0.2))
                v.SetWidth(MM(VD))
                v.SetNet(gnd)
                board.Add(v)
                vias.append((x, y))
                n += 1
            x += pitch
        y += pitch
    return n


def fix_orphan_pours(board):
    """Give every outer-layer GND pour fragment that has no via at least one via to the In1 GND plane."""
    gv = [t.GetPosition() for t in board.GetTracks() if isinstance(t, pcbnew.PCB_VIA) and t.GetNetname() == "GND"]
    added = 0
    for z in list(board.Zones()):
        if z.GetIsRuleArea() or z.GetNetname() != "GND" or z.GetLayer() not in (pcbnew.F_Cu, pcbnew.B_Cu):
            continue
        fp = z.GetFilledPolysList(z.GetLayer())
        for i in range(fp.OutlineCount()):
            o = fp.Outline(i)
            if any(o.PointInside(v) for v in gv):
                continue
            bb = o.BBox()
            # deflate so the whole via (r 0.2) plus thermal gap sits inside the fragment
            frag = pcbnew.SHAPE_POLY_SET()
            frag.AddOutline(o)
            frag.Deflate(MM(0.3), pcbnew.CORNER_STRATEGY_ROUND_ALL_CORNERS, MM(0.01))
            if frag.OutlineCount() == 0:
                continue
            area = (pcbnew.ToMM(bb.GetLeft()), pcbnew.ToMM(bb.GetTop()), pcbnew.ToMM(bb.GetRight()), pcbnew.ToMM(bb.GetBottom()))
            added += stitch_gnd_grid(board, pitch=0.25, clr=0.15, area=area, limit=2,
                                     region=lambda x, y, f=frag: f.Contains(V(x, y)))
    return added


def post_route_fixes(board):
    """Hand-checked connections the autorouter leaves open (clearances verified against all copper layers):
    * U1 J6 (MSEL strap, +3V3) sits inside the +1V1 island of In4, so its fan-out via has no +3V3 plane:
      0.15 mm In3 link to the +3V3 fan-out via of G7, just outside the island.
    * J3 pad 4 (Tag-Connect VCC sense, B.Cu) has no room for a via in the pogo field: short B.Cu stub to a
      via below the connector, landing on the In4 +3V3 plane."""
    def trk(layer, net, x0, y0, x1, y1, w):
        t = pcbnew.PCB_TRACK(board)
        t.SetLayer(layer)
        t.SetNet(board.FindNet(net))
        t.SetStart(V(x0, y0))
        t.SetEnd(V(x1, y1))
        t.SetWidth(MM(w))
        board.Add(t)

    def via(net, x, y):
        v = pcbnew.PCB_VIA(board)
        v.SetPosition(V(x, y))
        v.SetDrill(MM(0.2))
        v.SetWidth(MM(0.4))
        v.SetNet(board.FindNet(net))
        board.Add(v)

    j6 = ball_xy("J6")
    g7 = ball_xy("G7")
    trk(pcbnew.In3_Cu, "+3V3", j6[0] - 0.5, j6[1] - 0.5, g7[0] - 0.5, g7[1] - 0.5, 0.15)
    j3 = board.FindFootprintByReference("J3").FindPadByNumber("4").GetPosition()
    jx, jy = pcbnew.ToMM(j3.x), pcbnew.ToMM(j3.y)
    via("+3V3", jx - 0.30, jy + 0.705)
    trk(pcbnew.B_Cu, "+3V3", jx, jy, jx - 0.30, jy + 0.705, 0.2)

    # R11 pad 2 (JTAG TCK pull-down, GND) under the BGA: its B.Cu pour fragment has no via; own GND via
    # in the only free spot next to it (>= 0.147 mm to every other net on all layers)
    r11 = board.FindFootprintByReference("R11").FindPadByNumber("2").GetPosition()
    via("GND", 124.75, 133.99)
    trk(pcbnew.B_Cu, "GND", pcbnew.ToMM(r11.x), pcbnew.ToMM(r11.y), 124.75, 133.99, 0.2)

    # fan-out vias whose net was finished on the ball's own layer only (single-layer stub = dangling via)
    for t in list(board.GetTracks()):
        if isinstance(t, pcbnew.PCB_VIA) and t.GetNetname() not in ("GND", "+3V3", "+1V1"):
            p = t.GetPosition()
            touching = {s.GetLayer() for s in board.GetTracks()
                        if not isinstance(s, pcbnew.PCB_VIA) and s.GetNetCode() == t.GetNetCode()
                        and (s.GetStart() == p or s.GetEnd() == p)}
            if len(touching) == 1 and pcbnew.F_Cu in touching:
                board.Remove(t)

    # dangling track stubs left by incremental re-routing (an end that touches nothing of its own net)
    removed = True
    while removed:
        removed = False
        items = list(board.GetTracks())
        pads = [p for fp in board.GetFootprints() for p in fp.Pads()]
        for t in items:
            if isinstance(t, pcbnew.PCB_VIA):
                continue
            for end in (t.GetStart(), t.GetEnd()):
                hit = any(p.GetNetCode() == t.GetNetCode() and p.IsOnLayer(t.GetLayer()) and p.HitTest(end)
                          for p in pads)
                hit = hit or any(o is not t and o.GetNetCode() == t.GetNetCode() and
                                 (isinstance(o, pcbnew.PCB_VIA) or o.GetLayer() == t.GetLayer()) and
                                 o.HitTest(end, 1)
                                 for o in items)
                if not hit and t.GetNetname() not in ("GND", "+3V3", "+1V1"):
                    board.Remove(t)
                    removed = True
                    break
            if removed:
                break


def import_ses(ses):
    board = pcbnew.LoadBoard(str(PCB))
    assert pcbnew.ImportSpecctraSES(board, str(ses)), "SES import failed"
    pcbnew.SaveBoard(str(PCB), board)
    board = pcbnew.LoadBoard(str(PCB))          # fresh object model after the SES import
    board.GetDesignSettings().SetAuxOrigin(V(100.0, 176.0))
    add_branding(board)
    post_route_fixes(board)
    print(f"[..] {stitch_gnd_grid(board)} GND stitching vias")
    board.BuildConnectivity()
    for z in board.Zones():
        z.UnFill()
    ok = pcbnew.ZONE_FILLER(board).Fill(board.Zones())
    extra = fix_orphan_pours(board)
    if extra:
        for z in board.Zones():
            z.UnFill()
        ok = pcbnew.ZONE_FILLER(board).Fill(board.Zones())
    print(f"[..] zone refill {'ok' if ok else 'FAILED'}, {extra} orphan-pour vias")
    pcbnew.SaveBoard(str(PCB), board)
    n = sum(1 for t in board.GetTracks())
    print(f"[OK] imported {ses}: {n} track/via items", flush=True)
    os._exit(0)


if __name__ == "__main__":
    cmd = sys.argv[1] if len(sys.argv) > 1 else "build"
    if cmd == "build":
        build()
    elif cmd == "dsn":
        export_dsn(sys.argv[2])
    elif cmd == "import":
        import_ses(sys.argv[2])
    elif cmd == "fab":
        fab()
    else:
        raise SystemExit(__doc__)
