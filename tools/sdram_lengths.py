#!/usr/bin/env python3
"""Shortest copper paths in the Rev D SDRAM fanout, with 1 mm per via transition."""
from collections import defaultdict
import csv
from heapq import heappop, heappush
from itertools import count
from math import dist
import sys

import pcbnew
from build_card_pcb import PCB


def routes(board, name):
    graph = defaultdict(dict)

    def link(a, b, distance):
        graph[a][b] = graph[b][a] = distance

    tracks = [t for t in board.GetTracks() if t.GetNetname() == name]
    pads = {f"{f.GetReference()}.{p.GetNumber()}": p for f in board.GetFootprints()
            for p in f.Pads() if p.GetNetname() == name}
    source, = [key for key in pads if key.startswith("U5." if name == "SDRAM_CS1_N" else "U1.")]
    for t in tracks:
        if isinstance(t, pcbnew.PCB_VIA):
            continue
        points = [(*tuple(pt), t.GetLayer()) for pt in (t.GetStart(), t.GetEnd())]
        link(*points, t.GetLength() / 1e6)
        for point in points:
            for key, pad in pads.items():
                if pad.IsOnLayer(point[2]) and pad.HitTest(pcbnew.VECTOR2I(*point[:2])):
                    link(key, point, dist(point[:2], tuple(pad.GetPosition())) / 1e6)
    for via in tracks:
        if isinstance(via, pcbnew.PCB_VIA):
            x, y = via.GetPosition()
            for layer in board.GetEnabledLayers().CuStack():
                link((x, y, layer), (x, y), 0.5)

    seen = {}
    seq = count()
    todo = [(0, next(seq), source)]
    while todo:
        length, _, node = heappop(todo)
        if node in seen:
            continue
        seen[node] = length
        for neighbor, step in graph[node].items():
            if neighbor not in seen:
                heappush(todo, (length + step, next(seq), neighbor))
    for key in sorted(pads):
        if key != source:
            yield name, source, key, f"{seen[key]:.3f}"


if __name__ == "__main__":
    board = pcbnew.LoadBoard(str(PCB))
    writer = csv.writer(sys.stdout, lineterminator="\n")
    writer.writerow(["net", "source", "sink", "estimated_mm"])
    for net in sorted({t.GetNetname() for t in board.GetTracks() if t.GetNetname().startswith("SDRAM_")}):
        writer.writerows(routes(board, net))
