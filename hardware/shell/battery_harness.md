# 505068 battery connection · Rev D

The pack's original two-wire [PH 2.0 mm](https://www.jst.com/wp-content/uploads/2021/09/ePH.pdf)
plug mates directly with J4 on the PCB, a JST S2B-PH-SM4-TB side-entry header. No adapter or
separate harness is needed. The [listing](https://es.aliexpress.com/item/1005005989209697.html)
describes the PH2.0 two-pin lead: red is positive, black is negative. Before ordering, confirm that
the actual sample uses a PHR-2 housing.

| J4 contact | Silkscreen | Lead |
|---|---|---|
| 1 | `+` | Red, protected pack positive (VBAT) |
| 2 | `-` | Black, protected pack negative (GND) |

PH2.0 polarity is not standardized between vendors. Measure the unplugged pack and check which
J4 contact each lead reaches before the first connection. If they are reversed, re-pin the PHR-2
housing with a contact extraction tool. Do not cut and splice the leads. The protection circuit must
be part of the pack.

## Temperature sensing

The pack has no thermistor lead. RT1, a 10 kΩ NTC next to J4, drives the BQ24075 TS input. It
measures board temperature near the connector, not the cell surface. The pack's protection circuit
remains the primary safeguard. No sensor is attached to the pouch.

## Routing

J4 opens toward the upper board edge. Feed the plug from the tray through the 8 × 7 mm opening into
the end rail. Then pass it through the 8 × 6 mm channel and over the upper SDRAM, and plug it into J4.
Leave slack in the end rail and avoid sharp bends at the plug. The lead must not cross the
reset button or the USB-C receptacle. Trial-fit the lead length with a dummy pack. Do not close the
lid under pressure.

## Acceptance before use

1. With the pack unplugged, verify the open-circuit voltage and the lead polarity at the PHR-2 plug.
2. Verify the actual pack protection, permitted charge voltage/current and temperature limits.
3. On the unpowered board, measure about 10 kΩ between U12 TS (pin 1) and GND at 25 °C.
4. Qualify the hot and cold charge inhibit against the pack limits using the
   [BQ24075 specifications](https://www.ti.com/lit/ds/symlink/bq24075.pdf).
