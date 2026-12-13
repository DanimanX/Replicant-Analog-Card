# 505068 battery harness · Rev D

This is a separate cable assembly. Keep the battery's original plug intact. The
[listing](https://es.aliexpress.com/item/1005005989209697.html) describes a two-pin
PH2.0 lead. Confirm the actual sample mates and verify its polarity by measurement
before ordering the harness. There is no assumed PH pin polarity.

## Supplier specification

| Quantity | Part |
|---|---|
| 1 | Fully insulated inline mate for the pack's [PH 2.0 mm](https://www.jst.com/wp-content/uploads/2021/09/ePH.pdf) two-contact housing, with strain relief |
| 1 | [JST SHR-03V-S-B](https://www.jst.com/wp-content/uploads/2025/06/eSH.pdf) with three compatible pre-crimped leads for J4 |
| 1 | [SEMITEC 103JT](https://www.semitec-global.com/products/thermistor_jt/) insulated film thermistor, 10 kΩ at 25 °C, B = 3435 K, subject to cutoff qualification |
| 1 | Insulated return splice, abrasion protection and pack-approved electrically insulating sensor attachment |

| Harness connection | J4 contact |
|---|---|
| Measured protected pack positive | 1 (VBAT) |
| First thermistor terminal | 2 (BAT_NTC) |
| Measured protected pack negative and second thermistor terminal | 3 (GND) |

Use a supplier-made harness with one conductor per crimp. Place the return splice
off the pouch. Check current ratings at the actual wire gauge. The protection
circuit must be part of the pack. A bare board header with exposed leads is
unsuitable as an inline connector.

## Mechanical envelope

The end rail has a 34.5 × 12.3 × 7.5 mm internal envelope with clipped corners.
Reserve space for bends and insulation. Trial-fit the harness and determine lead
lengths with a dummy pack before ordering a batch. Feed the battery plug through
the 8 × 7 mm opening, with its exit at the upper edge of the tray. Route the flat
sensor through the adjacent 6 × 7 mm opening. The J4 leads leave through the
6 mm channel toward the PCB. Secure the insulated connection inside the end rail.

Use the sensor on the broad face of the pouch with the pack supplier's approved
attachment. The nominal 1.5 mm spare depth must accommodate the sensor, attachment,
production tolerances and cell expansion. Do not close the lid under pressure.

## Acceptance before use

1. With the harness disconnected, verify continuity, isolation between power
   conductors and about 10 kΩ from J4 contacts 2 to 3 at 25 °C.
2. Verify the actual pack protection, permitted charge voltage/current, temperature
   limits and polarity. Check the assembled harness output before mating J4.
3. Qualify the hot and cold inhibit thresholds against the pack limits using
   the [BQ24075 specifications](https://www.ti.com/lit/ds/symlink/bq24075.pdf).
   Include sensor tolerances and thermal lag. Keep TS connected to the sensor.
   A two-wire adapter alone does not supply the temperature signal.
