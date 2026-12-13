# Replicant Analog Card Rev D · first article

Use only the files in this directory from the same commit.

| Upload | File |
|---|---|
| PCB | [Gerbers and plated/non-plated drills](ReplicantCard_RevD_gerbers.zip) |
| BOM | [41 lines, 154 placements](bom_jlcpcb.csv) |
| Placement | [Double-sided assembly](cpl_jlcpcb.csv) |
| Design check | [KiCad DRC](drc_report.json) |

## Quote and CAM review

- Specify six layers, 1.0 mm finished board, ENIG and **resin-filled, copper-capped vias (POFV)**. Confirm filled vias at C48 and SW1. Order 30° bevel only on the 52 mm connector edge. Confirm the exposed contact length and finished thickness with CAM.
- Check the 57.5 × 76 mm outline, 32 contact fingers on F.Cu and 1.5 mm pitch. The CPL and drill origin is the lower-left corner of the bounding rectangle.
- Check pin 1 and orientation against the KiCad board in the assembler's preview, especially U1, U2/U3, U6, J1, J2, J4 and the LEDs. Review the actual stock and substitutions before payment. J3 and J5 are pad patterns.
- Confirm U12 = BQ24075RGTR, R27 = 1.5 kΩ and R36 = 68 kΩ. J4 is a JST S2B-PH-SM4-TB and RT1 is a 10 kΩ NTC. The protected 505068 with its [PH2.0 lead](../shell/battery_harness.md), printed parts and eight M2 × 8 mm thread-forming screws are separate purchases.

## First article acceptance

For Model 2A use the [Rev D SDRAM profile](../fpga_pinout/bringup/) before programming. Use the [battery connection notes](../../docs/HARDWARE.md#505068-integration), [mechanical notes](../../docs/HARDWARE.md#6-mechanical) and [bring-up checklist](../../docs/HARDWARE.md#8-bring-up-checklist). The first article must establish fit, rail sequencing, temperatures, charge termination, Pocket bus operation and SDRAM timing before a production order.
