# Replicant Analog Card

### Replicant Card — By DanimanX

[![Follow @DanimanX on X](https://img.shields.io/badge/follow-%40DanimanX-000000?logo=x&logoColor=white)](https://x.com/DanimanX)

An open-hardware **Intel Cyclone V compute card for the Analogue Pocket cartridge slot**. It has its own 29K-ALM
FPGA, 128 MB of SDRAM, a microSD boot slot and a LiPo power path. Everything ships ready to order from JLCPCB:
Gerbers, drill files, BOM and pick-and-place.

<p align="center">
  <img src="docs/media/replicant_card_pcb_3d.gif" alt="Replicant Card — animated 3D PCB render" width="720">
</p>
<p align="center"><em>Animated 3D render of the card: Cyclone V FBGA-484, two TSOP-54 SDRAMs, the power path, side USB-C, and microSD/flash/Tag-Connect on the bottom side.</em></p>

<p align="center">
  <img src="docs/media/replicant_card_assembly_3d.gif" alt="Replicant Card — exploded assembly with LiPo and 3D-printed shell" width="720">
</p>
<p align="center"><em>Exploded assembly: front shell → PCB → gap pad + aluminium spreader → 500 mAh 503035 LiPo → rear shell.</em></p>

> The two animations are renders of the earlier Rev B layout; the Rev C board in this repository keeps the same outline and stack-up.

### Rev C routed board (KiCad 10 render of the committed `.kicad_pcb`)

<p align="center">
  <img src="docs/media/replicant_card_routed_top.png" alt="Replicant Card Rev C routed board - component side" width="420">
  <img src="docs/media/replicant_card_routed_bottom.png" alt="Replicant Card Rev C routed board - bottom side" width="420">
</p>

## Highlights (Rev C)

| | |
|---|---|
| FPGA | Intel Cyclone V **5CEBA5F23C8N** (29,080 ALMs, FBGA-484). Pin-compatible with 5CEBA7F23C8N (56K ALMs) |
| Memory | 2 × 64 MB SDR SDRAM (IS42S16320F / AS4C32M16SB), 64 Mbit AS x4 configuration flash |
| Storage | microSD (SPI) on the left edge |
| Pocket interface | 32 ENIG gold fingers, 30 signals through **SN74LVC8T245 / LVC1T45 level translators** (safe in the Pocket's 3.3 V and 5 V cartridge modes) |
| Power | TPS2552 eFuse → TPS2116 USB-C/slot priority mux → **BQ24075 charger + power path** → 1.1 V / 2.5 V bucks + 3.3 V buck-boost |
| Battery | 1S LiPo 503035 (500 mAh) with NTC; ≈ 2.7 h typical in the Pocket, charges from USB-C |
| Battery LEDs | **Red = charging, green = charged** (visible through the rear shell) |
| PCB | 6 layers, 1.0 mm, ENIG, 57.5 × 76 mm, fully routed, KiCad DRC: 0 errors / 0 unconnected |
| Enclosure | Parametric OpenSCAD two-part shell, engraved "REPLICANT CARD — By DanimanX" |

Full electrical, mechanical and ordering details: **[docs/HARDWARE.md](docs/HARDWARE.md)**.

## Repository layout

```
hardware/
  replicant_card/        KiCad 10 project (routed .kicad_pcb, vendored footprint library)
  jlcpcb/                ReplicantCard_RevC_gerbers.zip, bom_jlcpcb.csv, cpl_jlcpcb.csv, DRC report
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

Reproduce the committed board exactly (no autorouter needed):

```bash
python3 tools/build_card_pcb.py build      # netlist, placement, BGA fan-out, plane stitching, zones
python3 tools/build_card_pcb.py import hardware/replicant_card/routing/replicant_card_routed.ses
python3 tools/build_card_pcb.py fab        # DRC gate -> Gerbers, drills, BOM, CPL, zip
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

`fab` refuses to write any file unless KiCad's DRC reports **zero errors and zero unconnected items**.

## Gateware

The card is the hardware half of a "compute in the cartridge, render in the Pocket" design. The Sega Model 2/2A
compute core that runs on it, and the matching Pocket-side core, live in
[DanimanX/DeadOrPocket](https://github.com/DanimanX/DeadOrPocket). Any Cyclone V design that respects
[`hardware/fpga_pinout/`](hardware/fpga_pinout/) can use the card.

## Status

Rev C is a complete, DRC-clean, fully routed design that has **not yet been built and tested**. See
[docs/HARDWARE.md §9](docs/HARDWARE.md#9-status-and-known-limitations) before ordering.

## Author

**DanimanX**: X [@DanimanX](https://x.com/DanimanX) · GitHub [@DanimanX](https://github.com/DanimanX)

## License

GPL-3.0. See [LICENSE](LICENSE). Replicant Card is an independent project and is not affiliated with Analogue.
