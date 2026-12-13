# Replicant Analog Card

### Replicant Card — By DanimanX

[![Follow @DanimanX on X](https://img.shields.io/badge/follow-%40DanimanX-000000?logo=x&logoColor=white)](https://x.com/DanimanX)

An open-hardware **Intel Cyclone V compute card for the Analogue Pocket cartridge slot**. It has its own 29K-ALM
FPGA, 128 MB of SDRAM, a microSD boot slot and a LiPo power path. The repository includes JLCPCB files:
Gerbers, drill files, BOM and pick-and-place.

> **Rev D prototype.** Order the [six-layer PCB and assembly files](hardware/jlcpcb/) with resin-filled, copper-capped vias and ENIG. Use the [Rev D pinout](hardware/fpga_pinout/replicant_card_pinout.tcl) and a [505068 that plugs its PH2.0 lead straight into J4](docs/HARDWARE.md#505068-integration). Verify pack protection and polarity before connection. Physical validation is pending.

<p align="center">
  <img src="docs/media/replicant_card_case.png" alt="Rev D compact shell with chamfered lid, recessed R and cyan accents" width="640">
</p>
<p align="center"><em>The lower 505068 tray cuts 23.5 mm from the overall height. Cyan and white details show optional paint in the engraved recesses.</em></p>

<p align="center">
  <img src="docs/media/replicant_card_pcb_3d.gif" alt="Replicant Card — animated 3D PCB render" width="720">
</p>
<p align="center"><em>Animated 3D render of the card: Cyclone V FBGA-484, two TSOP-54 SDRAMs, the power path, side USB-C, and microSD/flash/Tag-Connect on the bottom side.</em></p>

<p align="center">
  <img src="docs/media/replicant_card_assembly_3d.gif" alt="Replicant Card — exploded assembly with LiPo and 3D-printed shell" width="720">
</p>
<p align="center"><em>Rev D assembly with the front shell, PCB, rear frame, 505068 pouch and removable lid.</em></p>

> Renders use the routed board and printable geometry. The battery, U12 and Y1 use simplified models. Wiring and fasteners are omitted.

### Rev D routed board (KiCad 10 render of the committed `.kicad_pcb`)

<p align="center">
  <img src="docs/media/replicant_card_routed_top.png" alt="Replicant Card Rev D routed board - component side" width="420">
  <img src="docs/media/replicant_card_routed_bottom.png" alt="Replicant Card Rev D routed board - bottom side" width="420">
</p>

## Highlights (Rev D)

| | |
|---|---|
| FPGA | Intel Cyclone V **5CEBA5F23C8N** (29,080 ALMs, FBGA-484). Pin-compatible with 5CEBA7F23C8N (56K ALMs) |
| Memory | 2 × 64 MB SDR SDRAM (IS42S16320F / AS4C32M16SB), 64 Mbit AS x4 configuration flash |
| Storage | microSD (SPI) on the left edge |
| Pocket interface | 32 ENIG gold fingers, 30 signals through **SN74LVC8T245 / LVC1T45 level translators** (safe in the Pocket's 3.3 V and 5 V cartridge modes) |
| Power | TPS2552 eFuse → TPS2116 USB-C/slot priority mux → **BQ24075 charger + power path** → 1.1 V / 2.5 V bucks + 3.3 V buck-boost |
| Battery | 1S 505068, 68 × 50 × 5 mm nominal, PH2.0 2P plugged directly into J4 (1 = +, 2 = −); on-board 10 kΩ NTC on TS |
| Battery LEDs | Red indicates charging and green indicates idle or complete. A right-side window is provided for both LEDs. |
| PCB | 6 layers, 1.0 mm, ENIG, 57.5 × 76 mm, fully routed, KiCad DRC: 0 errors / 0 unconnected |
| Enclosure | Three-piece OpenSCAD shell with beveled lid, engraved monogram and integrated fasteners |

Full electrical, mechanical and ordering details: **[docs/HARDWARE.md](docs/HARDWARE.md)**.

## Repository layout

```
hardware/
  replicant_card/        KiCad 10 project (routed .kicad_pcb, vendored footprint library)
  jlcpcb/                ReplicantCard_RevD_gerbers.zip, bom_jlcpcb.csv, cpl_jlcpcb.csv, DRC report
  shell/                 replicant_card_shell.scad (+ STL)
  fpga_pinout/           Quartus pin report + locked pin assignments (the FPGA <-> board contract)
tools/
  build_card_pcb.py      netlist + placement + fan-out + planes  ->  DSN  ->  (Freerouting)  ->  SES  ->  fab outputs
docs/
  HARDWARE.md            schematic-level description, power budget, ordering guide, bring-up checklist
```

## Rebuilding the board

Requirements: KiCad 10 (`pcbnew` Python module and `kicad-cli`), Java 21+ and
[Freerouting](https://github.com/freerouting/freerouting) 2.1.

Rebuild the routed design (no autorouter needed):

```bash
python3 tools/build_card_pcb.py build      # netlist, placement, BGA fan-out, plane stitching, zones
python3 tools/build_card_pcb.py import hardware/replicant_card/routing/replicant_card_routed.ses
python3 tools/build_card_pcb.py fab        # DRC gate -> Gerbers, drills, BOM, CPL, zip
python3 tools/check_release.py             # KiCad 10 pcbnew and Python 3
```

Re-route from scratch after changing placement or the netlist:

```bash
python3 tools/build_card_pcb.py build
python3 tools/build_card_pcb.py dsn /tmp/card.dsn     # Specctra export (In1 GND / In4 3V3 declared as planes)
java -jar freerouting-2.1.0.jar -de /tmp/card.dsn -do /tmp/card.ses -mt 16 \
     --router.job_timeout="00:12:00" --router.optimizer.enabled=false --gui.enabled=false
python3 tools/build_card_pcb.py import /tmp/card.ses  # post-route fixes, GND stitching, refill, branding
```

If a few connections remain, export again with `RIP_NETS=NET1,NET2 python3 tools/build_card_pcb.py dsn ...` to keep the
existing wiring, rip only those nets, and route incrementally.

`fab` refuses to write any file unless KiCad's DRC reports **zero enabled violations and zero unconnected items**.

## Gateware

For a Model 2A first article, use the [Rev D bring-up profile](hardware/fpga_pinout/bringup/).
It applies the corrected cartridge pinout and sets up the shared SDRAM byte masks,
read alignment and 80 MHz memory clock. The original 100 MHz configuration misses
external timing in a post-fit analysis. The 50 MHz system and 25 MHz CPU clocks stay unchanged.

The card is the hardware half of a "compute in the cartridge, render in the Pocket" design. The Sega Model 2/2A
compute core that runs on it, and the matching Pocket-side core, live in
[DanimanX/DeadOrPocket](https://github.com/DanimanX/DeadOrPocket). Any Cyclone V design that respects
[`hardware/fpga_pinout/`](hardware/fpga_pinout/) can use the card.

## Status

Rev D is routed and DRC-clean. **No physical prototype has been tested.** External I/O timing remains unverified. See
[docs/HARDWARE.md §9](docs/HARDWARE.md#9-status-and-known-limitations) before ordering.

## Author

**DanimanX**: X [@DanimanX](https://x.com/DanimanX) · GitHub [@DanimanX](https://github.com/DanimanX)

## License

GPL-3.0. See [LICENSE](LICENSE). Replicant Card is an independent project and is not affiliated with Analogue.
