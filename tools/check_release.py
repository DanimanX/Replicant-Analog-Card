#!/usr/bin/env python3
"""Cross-check the Rev D fabrication package, pinout and printable solids."""
import csv
import json
import re
import zipfile
from collections import Counter, defaultdict

import pcbnew
import build_card_pcb as card

if not __debug__:
    raise RuntimeError("Run without -O to enable validation")

board = pcbnew.LoadBoard(str(card.PCB))
parts = {f.GetReference(): f for f in board.GetFootprints()}
assert board.GetCopperLayerCount() == 6
assert board.GetDesignSettings().GetBoardThickness() == pcbnew.FromMM(1)
ids = re.findall(r'\(uuid "([^"]+)"\)', card.PCB.read_text())
assert ids and len(ids) == len(set(ids)), "duplicated KiCad UUID"
drc = json.loads((card.FAB / "drc_report.json").read_text())
assert set(drc["included_severities"]) >= {"error", "warning"}
assert not drc["violations"] and not drc["unconnected_items"]


def net(ref, pad):
    return parts[ref].FindPadByNumber(str(pad)).GetNetname()


assert str(parts["J4"].GetFPID().GetLibItemName()).startswith("JST_PH_S2B-PH-SM4-TB")
assert [net("J4", n) for n in (1, 2)] == ["VBAT", "GND"]      # PH2.0: 1 = +, 2 = -
assert [net("RT1", n) for n in (1, 2)] == ["BAT_NTC", "GND"]  # on-board TS thermistor
assert net("U12", 1) == "BAT_NTC"
for ref, pin, value, signal in (("R27", 16, "1.5k", "BQ_ISET"), ("R36", 14, "68k", "BQ_TMR")):
    assert parts[ref].GetValue() == value
    assert net(ref, 1) == net("U12", pin) == signal and net(ref, 2) == "GND"
for ball, signal in card.fpga_ball_nets().items():
    assert net("U1", ball) == signal, (ball, signal)
assert net("J5", 1) == "VCART" and net("J5", 32) == "GND"
for i, sig in enumerate(card.BUS_ORDER):
    edge = card.EDGE_OF[sig]
    rn = f"RN{i // 4 + 1}"
    assert net("J5", edge) == f"EDGE_P{edge}"
    assert net(rn, 1 + i % 4) == card.tb(sig)
    assert net(rn, 8 - i % 4) == card.sig_net(sig)
    if i == 29:
        ref, a, b = "U18", 3, 4
    else:
        index, ch = divmod(i - 5, 8) if i >= 5 else (-1, i)
        ref, a, b = f"U{15 + index}", 3 + ch, 21 - ch
    assert net(ref, a) == card.edge(sig) and net(ref, b) == card.tb(sig), sig


def rows(name):
    with (card.FAB / name).open(newline="") as stream:
        return list(csv.reader(stream))[1:]


bom = []
for value, refs, footprint, mpn, lcsc, qty in rows("bom_jlcpcb.csv"):
    assert len(refs.split(",")) == int(qty)
    for ref in refs.split(","):
        f = parts[ref]
        assert (value, footprint, mpn, lcsc) == (
            f.GetValue(), str(f.GetFPID().GetLibItemName()), f.GetFieldText("MPN"), f.GetFieldText("LCSC"))
        bom.append(ref)
cpl = rows("cpl_jlcpcb.csv")
assert Counter(bom) == Counter(r[0] for r in cpl) == Counter(set(parts) - {"J3", "J5"})
for ref, x, y, side, angle in cpl:
    f = parts[ref]
    p = f.GetPosition()
    assert x == f"{pcbnew.ToMM(p.x)-100:.3f}mm" and y == f"{176-pcbnew.ToMM(p.y):.3f}mm"
    assert side == ("Bottom" if f.IsFlipped() else "Top")
    assert float(angle) == f.GetOrientationDegrees() % 360

with zipfile.ZipFile(card.FAB / f"{card.BRAND_FILE}_gerbers.zip") as archive:
    assert archive.testzip() is None
    layers = "F_Cu In1_Cu In2_Cu In3_Cu In4_Cu B_Cu F_Mask B_Mask F_Paste B_Paste F_Silkscreen B_Silkscreen Edge_Cuts"
    for layer in layers.split():
        assert b"M02*" in archive.read(f"replicant_card-{layer}.gbr")
    for drill in ("PTH", "NPTH"):
        assert b"M30" in archive.read(f"replicant_card-{drill}.drl")

# Each oriented edge has one opposite edge. Count connected shells separately.
mesh = card.ROOT / "hardware/shell/replicant_card_shell.stl"
vertices = [tuple(map(float, line.split()[1:])) for line in mesh.read_text().splitlines() if "vertex" in line]
edges = Counter()
graph = defaultdict(set)
for i in range(0, len(vertices), 3):
    a, b, c = vertices[i:i+3]
    for u, v in ((a, b), (b, c), (c, a)):
        edges[u, v] += 1
        graph[u].add(v)
assert all(u != v and n == edges[v, u] == 1 for (u, v), n in edges.items())
solids = 0
while graph:
    todo = [next(iter(graph))]
    while todo:
        todo.extend(graph.pop(todo.pop(), ()))
    solids += 1
assert solids == 3
print(f"{len(bom)} placements, 30 bus signals, 13 Gerbers, two drills, {solids} closed shell parts verified")
