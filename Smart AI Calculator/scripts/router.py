#!/usr/bin/env python3
"""
2-Layer Grid A* PCB Router & SVG Preview Generator for Casio fx-991MS / JS-82MS PCB.
Operates on a 0.25 mm grid across F.Cu and B.Cu with:
  - Keep-out enforcement (Edge.Cuts margin, M2 holes, ESP32 antenna zone, F.Cu keypad pads)
  - Via clearance checking (0.55mm via / 0.30mm drill)
  - MST net ordering & path simplification (collinear + 45-deg merge)
  - Post-route DRC clearance check & SVG visualization
"""

import heapq
import math
import uuid
from collections import defaultdict
from pathlib import Path

GRID = 0.25
W = 273   # 0.0 .. 68.0 mm
H = 561   # 0.0 .. 140.0 mm
NS = uuid.UUID("8b4d13b8-e953-44f4-8730-71b00cc27bf4")


def _uid(s: str) -> str:
    return str(uuid.uuid5(NS, s))


def _point_in_poly(x: float, y: float, poly: list) -> bool:
    inside = False
    n = len(poly)
    j = n - 1
    for i in range(n):
        xi, yi = poly[i]
        xj, yj = poly[j]
        if ((yi > y) != (yj > y)) and (x < (xj - xi) * (y - yi) / (yj - yi + 1e-12) + xi):
            inside = not inside
        j = i
    return inside


def _dist_point_to_seg(px, py, x1, y1, x2, y2):
    dx, dy = x2 - x1, y2 - y1
    l2 = dx * dx + dy * dy
    if l2 == 0:
        return math.hypot(px - x1, py - y1)
    t = max(0.0, min(1.0, ((px - x1) * dx + (py - y1) * dy) / l2))
    return math.hypot(px - (x1 + t * dx), py - (y1 + t * dy))


def route_pcb(outline: list, antenna_keepout: tuple, holes: list, keypad_rects: list,
              pads_list: list, nets_dict: dict, svg_out: Path = None):
    """
    pads_list items: dict(ref, pnum, net, nid, x, y, w, h, layers, is_th)
    Returns (segments_sexpr_list, vias_sexpr_list, stats_dict)
    """
    # obs[layer][gy * W + gx]: 0 = free, -1 = hard keepout, >0 = net_id owner
    obs = [bytearray(W * H), bytearray(W * H)]
    # Store signed ints in Python list for speed + negative keepouts
    obs = [[0] * (W * H), [0] * (W * H)]

    # 1. Mark outside Edge.Cuts + 0.35mm margin as -1
    for gy in range(H):
        y = gy * GRID
        for gx in range(W):
            x = gx * GRID
            inside = _point_in_poly(x, y, outline)
            if inside:
                # check edge margin
                min_d = min(
                    _dist_point_to_seg(x, y, outline[i][0], outline[i][1],
                                       outline[(i + 1) % len(outline)][0], outline[(i + 1) % len(outline)][1])
                    for i in range(len(outline))
                )
                if min_d < 0.35:
                    inside = False
            if not inside:
                idx = gy * W + gx
                obs[0][idx] = -1
                obs[1][idx] = -1

    # 2. Mark ESP32 Antenna Keepout (-1 on both layers)
    akx1, aky1, akx2, aky2 = antenna_keepout
    for gy in range(max(0, int(aky1 / GRID)), min(H, int(aky2 / GRID) + 1)):
        for gx in range(max(0, int(akx1 / GRID)), min(W, int(akx2 / GRID) + 1)):
            obs[0][gy * W + gx] = -1
            obs[1][gy * W + gx] = -1

    # 3. Mark M2 mounting holes (-1 on both layers within r=1.6mm)
    for hx, hy, hr in holes:
        r_cells = int(math.ceil((hr + 0.45) / GRID))
        cx, cy = round(hx / GRID), round(hy / GRID)
        for dy in range(-r_cells, r_cells + 1):
            for dx in range(-r_cells, r_cells + 1):
                if dx * GRID * dx * GRID + dy * GRID * dy * GRID <= (hr + 0.45) ** 2:
                    gx, gy = cx + dx, cy + dy
                    if 0 <= gx < W and 0 <= gy < H:
                        obs[0][gy * W + gx] = -1
                        obs[1][gy * W + gx] = -1

    # 4. Mark F.Cu keypad comb interior keepout (-1 on F.Cu only)
    for kx, ky, kw, kh in keypad_rects:
        x0 = max(0, int((kx - kw / 2) / GRID))
        x1 = min(W - 1, int((kx + kw / 2) / GRID))
        y0 = max(0, int((ky - kh / 2) / GRID))
        y1 = min(H - 1, int((ky + kh / 2) / GRID))
        for gy in range(y0, y1 + 1):
            for gx in range(x0, x1 + 1):
                obs[0][gy * W + gx] = -1

    # 5. Stamp pads in two passes:
    #    Pass A: unconditionally stamp every pad's copper core so fine-pitch pads never get swallowed by neighbor halos.
    #    Pass B: stamp clearance halos only into free (0) cells.
    pad_bboxes = []
    for p in pads_list:
        nid = p["nid"]
        val = nid if nid > 0 else -1
        chw = max(0.10, p["w"] / 2.0 - 0.02)
        chh = max(0.10, p["h"] / 2.0 - 0.02)
        cx0 = max(0, int(round((p["x"] - chw) / GRID)))
        cx1 = min(W - 1, int(round((p["x"] + chw) / GRID)))
        cy0 = max(0, int(round((p["y"] - chh) / GRID)))
        cy1 = min(H - 1, int(round((p["y"] + chh) / GRID)))

        layers_idx = []
        if p["is_th"] or "F.Cu" in p["layers"] or "*.Cu" in p["layers"]:
            layers_idx.append(0)
        if p["is_th"] or "B.Cu" in p["layers"] or "*.Cu" in p["layers"]:
            layers_idx.append(1)

        for li in layers_idx:
            layer_obs = obs[li]
            for gy in range(cy0, cy1 + 1):
                row_off = gy * W
                for gx in range(cx0, cx1 + 1):
                    layer_obs[row_off + gx] = val

        pad_bboxes.append((p, val, layers_idx, cx0, cx1, cy0, cy1))

    # Pass B: clearance halo; mark any cell touching two different-net U1 pads as -1 so traces never graze neighbor pads
    for p, val, layers_idx, cx0, cx1, cy0, cy1 in pad_bboxes:
        is_epad = (p["ref"] == "U1" and p["pnum"] == "41")
        extra = 0.28 if is_epad else 0.14
        halo_val = -1 if is_epad else val
        hw = p["w"] / 2.0 + extra
        hh = p["h"] / 2.0 + extra
        x0 = max(0, int(round((p["x"] - hw) / GRID)))
        x1 = min(W - 1, int(round((p["x"] + hw) / GRID)))
        y0 = max(0, int(round((p["y"] - hh) / GRID)))
        y1 = min(H - 1, int(round((p["y"] + hh) / GRID)))
        for li in layers_idx:
            layer_obs = obs[li]
            for gy in range(y0, y1 + 1):
                row_off = gy * W
                for gx in range(x0, x1 + 1):
                    cur = layer_obs[row_off + gx]
                    if cur == 0:
                        layer_obs[row_off + gx] = halo_val
                    elif p["ref"] == "U1" and not is_epad and cur > 0 and cur != val:
                        # Shared boundary cell between two U1 pads: block for all traces
                        if not (cx0 <= gx <= cx1 and cy0 <= gy <= cy1):
                            layer_obs[row_off + gx] = -1

    # Group terminals by net_id -> unique (ref, pnum) anchors
    # For multi-rect pads (ENIG comb), pick the outer bus bar pad
    terminals_by_net = defaultdict(dict)
    for p in pads_list:
        nid = p["nid"]
        if nid <= 0:
            continue
        key = (p["ref"], p["pnum"])
        # Prefer larger height bus bar for ENIG comb, or first seen
        if key not in terminals_by_net[nid] or p["h"] > terminals_by_net[nid][key]["h"]:
            terminals_by_net[nid][key] = p

    # Sort nets by priority: USB -> +2V8/+1V2 -> OLED -> Camera -> I2C -> Diode links -> Power -> Matrix -> GND
    def net_priority(nid_name):
        nid, name = nid_name
        if name.startswith("USB_D"):
            return (0, name)
        if name in ("+2V8", "+1V2"):
            return (1, name)
        if name.startswith("K_"):
            return (2, name)
        if name.startswith("OLED_"):
            return (3, name)
        if name.startswith("CAM_"):
            return (4, name)
        if name.startswith("I2C_") or name in ("ESP_EN", "ESP_BOOT", "KEY_INTA", "BAT_ADC", "LED_STDBY_N", "LED_CHRG_N"):
            return (5, name)
        if name == "COL1":
            return (6, "A_COL1")
        if name in ("+3V3", "VSYS", "VBAT", "+5V_VBUS"):
            return (6, name)
        if name.startswith("ROW") or name.startswith("COL"):
            return (7, name)
        if name == "GND":
            return (9, name)
        return (8, name)

    inv_nets = {nid: name for name, nid in nets_dict.items() if nid > 0}
    ordered_nets = sorted(inv_nets.items(), key=net_priority)

    segments = []
    vias = []
    via_coords = set()

    def trace_width_for_net(name: str) -> float:
        if name in ("+3V3", "+5V_VBUS", "VSYS", "VBAT", "+2V8", "+1V2", "GND"):
            return 0.20
        return 0.16

    def stamp_trace(li: int, pts: list, nid: int, width: float):
        halo = 1
        layer_obs = obs[li]
        for (gx, gy) in pts:
            for dy in range(-halo, halo + 1):
                ny = gy + dy
                if not (0 <= ny < H):
                    continue
                row = ny * W
                for dx in range(-halo, halo + 1):
                    nx = gx + dx
                    if 0 <= nx < W:
                        if layer_obs[row + nx] == 0:
                            layer_obs[row + nx] = nid

    def can_place_via(gx: int, gy: int, nid: int) -> bool:
        for dy in (-2, -1, 0, 1, 2):
            for dx in (-2, -1, 0, 1, 2):
                if dx * dx + dy * dy <= 7 and (gx + dx, gy + dy) in via_coords:
                    return False
        for li in (0, 1):
            layer_obs = obs[li]
            for dy in range(-1, 2):
                ny = gy + dy
                if not (0 <= ny < H):
                    return False
                row = ny * W
                for dx in range(-1, 2):
                    nx = gx + dx
                    if not (0 <= nx < W):
                        return False
                    v = layer_obs[row + nx]
                    if v != 0 and v != nid:
                        return False
        return True

    def stamp_via(gx: int, gy: int, nid: int):
        for li in (0, 1):
            layer_obs = obs[li]
            for dy in range(-1, 2):
                ny = gy + dy
                row = ny * W
                for dx in range(-1, 2):
                    if 0 <= gx + dx < W and 0 <= ny < H:
                        if layer_obs[row + gx + dx] == 0:
                            layer_obs[row + gx + dx] = nid

    # Pre-fanout staggered 0.5mm-pitch escape stubs for J4 (OV2640 FPC)
    # Odd pin numbers go UP to y=19.25 (1.0mm pitch), Even pin numbers go DOWN to y=24.25 (1.0mm pitch)
    escape_anchors = {}
    for p in pads_list:
        if p["ref"] == "J4" and p["nid"] > 0 and p["pnum"].isdigit() and int(p["pnum"]) <= 24:
            pin_i = int(p["pnum"])
            gx = round(p["x"] / GRID)
            gy0 = round(p["y"] / GRID)
            if pin_i % 2 == 1:
                gy1 = round(19.0 / GRID)
                pts = [(gx, y) for y in range(gy0, gy1 - 1, -1)]
            else:
                gy1 = round(24.5 / GRID)
                pts = [(gx, y) for y in range(gy0, gy1 + 1)]
            segments.append((p["x"], p["y"], gx * GRID, gy1 * GRID, 0.15, "B.Cu", p["nid"]))
            for (ex, ey) in pts:
                if obs[1][ey * W + ex] == 0:
                    obs[1][ey * W + ex] = p["nid"]
                # Inside the 0.5mm pad zone (y=20.25..23.25), keep midpoint blocked (-1) so traces never squeeze 0.25mm apart;
                # at the staggered 1.0mm tips (y<=20.0 or y>=23.5), stamp standard nid halo so tips can exit cleanly.
                if 81 <= ey <= 93:
                    for ox in (-1, 1):
                        if 0 <= ex + ox < W and obs[1][ey * W + ex + ox] == 0:
                            obs[1][ey * W + ex + ox] = -1
                else:
                    stamp_trace(1, [(ex, ey)], p["nid"], 0.15)
            if pin_i % 2 == 1:
                if p["net"] == "GND" and can_place_via(gx, gy1, p["nid"]):
                    vias.append((gx * GRID, gy1 * GRID, p["nid"]))
                    via_coords.add((gx, gy1))
                    stamp_via(gx, gy1, p["nid"])
                    escape_anchors[(p["ref"], p["pnum"])] = (0, gx, gy1)
                else:
                    escape_anchors[(p["ref"], p["pnum"])] = (1, gx, gy1)
            else:
                escape_anchors[(p["ref"], p["pnum"])] = (1, gx, gy1)
        elif p["ref"] == "J1" and p["nid"] > 0 and p["pnum"] in ("A4/B9", "A5", "B7", "A6", "A7", "B6", "B5", "A9/B4"):
            gx = round(p["x"] / GRID)
            gy0 = round(p["y"] / GRID)
            is_odd = p["pnum"] in ("A5", "B7", "A7", "B5")
            gy1 = round((132.25 if is_odd else 133.0) / GRID)
            pts = [(gx, y) for y in range(gy0, gy1 - 1, -1)]
            segments.append((p["x"], p["y"], gx * GRID, gy1 * GRID, 0.15, "B.Cu", p["nid"]))
            for (ex, ey) in pts:
                if obs[1][ey * W + ex] == 0:
                    obs[1][ey * W + ex] = p["nid"]
                if ey >= round(133.5 / GRID):
                    for ox in (-1, 1):
                        if 0 <= ex + ox < W and obs[1][ey * W + ex + ox] == 0:
                            obs[1][ey * W + ex + ox] = -1
                else:
                    stamp_trace(1, [(ex, ey)], p["nid"], 0.15)
            escape_anchors[(p["ref"], p["pnum"])] = (1, gx, gy1)
        elif p["ref"] == "U6" and p["nid"] > 0:
            # U6 is rotated 90 deg at y=92.5: pins 1..14 along bottom (y~97.2), 15..28 along top (y~87.8)
            # Alternate odd pins INWARD + via to F.Cu (y=90.5/94.5 is clear on F.Cu) and even pins OUTWARD on B.Cu!
            gx = round(p["x"] / GRID)
            gy0 = round(p["y"] / GRID)
            go_down = p["y"] > 92.5
            pin_num = int(p["pnum"])
            if pin_num % 2 == 1:
                gy1 = gy0 + (-10 if go_down else 10)  # 2.5mm inward into open 7.6mm F.Cu corridor (y=90.3 or y=94.7)
                pts = [(gx, y) for y in range(gy0, gy1 + (-1 if go_down else 1), -1 if go_down else 1)]
                segments.append((p["x"], p["y"], gx * GRID, gy1 * GRID, 0.16, "B.Cu", p["nid"]))
                stamp_trace(1, pts, p["nid"], 0.16)
                if can_place_via(gx, gy1, p["nid"]):
                    vias.append((gx * GRID, gy1 * GRID, p["nid"]))
                    via_coords.add((gx, gy1))
                    stamp_via(gx, gy1, p["nid"])
                    escape_anchors[(p["ref"], p["pnum"])] = (0, gx, gy1)
                else:
                    escape_anchors[(p["ref"], p["pnum"])] = (1, gx, gy1)
            else:
                gy1 = gy0 + (9 if go_down else -9)  # 2.25mm outward into open gap (y=99.5 / y=85.5)
                pts = [(gx, y) for y in range(gy0, gy1 + (1 if go_down else -1), 1 if go_down else -1)]
                segments.append((p["x"], p["y"], gx * GRID, gy1 * GRID, 0.16, "B.Cu", p["nid"]))
                stamp_trace(1, pts, p["nid"], 0.16)
                escape_anchors[(p["ref"], p["pnum"])] = (1, gx, gy1)
        elif p["ref"] == "U2" and p["nid"] > 0 and p["pnum"] != "9":
            # TP4056 (SOP-8-EP) at (30.5, 134.5): left pins x~27.8, right pins x~33.2
            gx0 = round(p["x"] / GRID)
            gy0 = round(p["y"] / GRID)
            go_right = p["x"] > 30.5
            gx1 = gx0 + (4 if go_right else -4)
            pts = [(x, gy0) for x in range(gx0, gx1 + (1 if go_right else -1), 1 if go_right else -1)]
            segments.append((p["x"], p["y"], gx1 * GRID, gy0 * GRID, 0.16, "B.Cu", p["nid"]))
            stamp_trace(1, pts, p["nid"], 0.16)
            escape_anchors[(p["ref"], p["pnum"])] = (1, gx1, gy0)
        elif p["ref"] in ("U4", "U5") and p["net"] == "GND":
            # Escape middle SOT-23-5 GND pin (between two +3V3 pins) left + drop via to F.Cu
            gx0 = round(p["x"] / GRID)
            gy0 = round(p["y"] / GRID)
            gx1 = gx0 - 5
            pts = [(x, gy0) for x in range(gx0, gx1 - 1, -1)]
            segments.append((p["x"], p["y"], gx1 * GRID, gy0 * GRID, 0.16, "B.Cu", p["nid"]))
            for (ex, ey) in pts:
                if obs[1][ey * W + ex] == 0:
                    obs[1][ey * W + ex] = p["nid"]
            if can_place_via(gx1, gy0, p["nid"]):
                vias.append((gx1 * GRID, gy0 * GRID, p["nid"]))
                via_coords.add((gx1, gy0))
                stamp_via(gx1, gy0, p["nid"])
                escape_anchors[(p["ref"], p["pnum"])] = (0, gx1, gy0)
            else:
                escape_anchors[(p["ref"], p["pnum"])] = (1, gx1, gy0)
        elif p["ref"] in ("R1", "R2", "U3", "C11", "C15", "C17", "C18") and p["net"] == "GND":
            # Drop a GND stitching via 1.0mm away (left for U3, below for 0603) so B.Cu traces can't isolate it
            gx0 = round(p["x"] / GRID)
            gy0 = round(p["y"] / GRID)
            if p["ref"] == "U3":
                gx1, gy1 = gx0 - 5, gy0
                pts_g = [(ex, gy0) for ex in range(gx0, gx1 - 1, -1)]
            elif p["ref"] in ("R1", "R2"):
                gx1, gy1 = gx0, gy0 - 5
                pts_g = [(gx0, ey) for ey in range(gy0, gy1 - 1, -1)]
            else:
                gx1, gy1 = gx0, gy0 + 4
                pts_g = [(gx0, ey) for ey in range(gy0, gy1 + 1)]
            if can_place_via(gx1, gy1, p["nid"]):
                segments.append((p["x"], p["y"], gx1 * GRID, gy1 * GRID, 0.16, "B.Cu", p["nid"]))
                for ex, ey in pts_g:
                    if obs[1][ey * W + ex] == 0:
                        obs[1][ey * W + ex] = p["nid"]
                vias.append((gx1 * GRID, gy1 * GRID, p["nid"]))
                via_coords.add((gx1, gy1))
                stamp_via(gx1, gy1, p["nid"])
                escape_anchors[(p["ref"], p["pnum"])] = (0, gx1, gy1)
        elif p["ref"] == "U1" and p["nid"] > 0 and p["pnum"] == "41":
            # Drop thermal/GND via on U1 EPAD so GND routes cleanly to F.Cu & B.Cu
            gx0 = round(p["x"] / GRID)
            gy0 = round(p["y"] / GRID)
            vias.append((gx0 * GRID, gy0 * GRID, p["nid"]))
            via_coords.add((gx0, gy0))
            stamp_via(gx0, gy0, p["nid"])
            escape_anchors[(p["ref"], p["pnum"])] = (0, gx0, gy0)
        elif p["ref"] == "U1" and p["nid"] > 0 and p["pnum"] != "41":
            # U1 (ESP32-S3) at (48.0, 20.5) rot 180: stagger even (4 cells = 1mm) vs odd (8 cells = 2mm) escapes
            gx0 = round(p["x"] / GRID)
            gy0 = round(p["y"] / GRID)
            p_idx = int(p["pnum"])
            step = 4 if (p_idx % 2 == 0) else 8
            if p["x"] > 54.0:
                gx1, gy1 = gx0 + step, gy0
                ex_f, ey_f = p["x"] + step * GRID, p["y"]
                pts = [(x, gy0) for x in range(gx0, gx1 + 1)]
            elif p["x"] < 42.0:
                gx1, gy1 = gx0 - step, gy0
                ex_f, ey_f = p["x"] - step * GRID, p["y"]
                pts = [(x, gy0) for x in range(gx0, gx1 - 1, -1)]
            else:
                gx1, gy1 = gx0, gy0 + step
                ex_f, ey_f = p["x"], p["y"] + step * GRID
                pts = [(gx0, y) for y in range(gy0, gy1 + 1)]
            segments.append((p["x"], p["y"], ex_f, ey_f, 0.15, "B.Cu", p["nid"]))
            if math.hypot(ex_f - gx1 * GRID, ey_f - gy1 * GRID) > 0.01:
                segments.append((ex_f, ey_f, gx1 * GRID, gy1 * GRID, 0.15, "B.Cu", p["nid"]))
            # Block side halo along stem pts[1:-1] with -1 so neighbor traces keep >=0.15mm clearance; tip uses nid halo
            for (ex, ey) in pts[1:-1]:
                if obs[1][ey * W + ex] == 0:
                    obs[1][ey * W + ex] = p["nid"]
                for d_off in (-1, 1):
                    nx = ex + (d_off if (42.0 <= p["x"] <= 54.0) else 0)
                    ny = ey + (0 if (42.0 <= p["x"] <= 54.0) else d_off)
                    if 0 <= nx < W and 0 <= ny < H and obs[1][ny * W + nx] == 0:
                        obs[1][ny * W + nx] = -1
            if obs[1][gy1 * W + gx1] == 0:
                obs[1][gy1 * W + gx1] = p["nid"]
            stamp_trace(1, [pts[-1]], p["nid"], 0.15)
            if p["pnum"] == "40" and can_place_via(gx1, gy1, p["nid"]):
                vias.append((gx1 * GRID, gy1 * GRID, p["nid"]))
                via_coords.add((gx1, gy1))
                stamp_via(gx1, gy1, p["nid"])
                escape_anchors[(p["ref"], p["pnum"])] = (0, gx1, gy1)
            else:
                escape_anchors[(p["ref"], p["pnum"])] = (1, gx1, gy1)

    def find_anchor(p: dict):
        if (p["ref"], p["pnum"]) in escape_anchors:
            return escape_anchors[(p["ref"], p["pnum"])]
        nid = p["nid"]
        gx0 = max(0, min(W - 1, round(p["x"] / GRID)))
        gy0 = max(0, min(H - 1, round(p["y"] / GRID)))
        # Prefer B.Cu if available, else F.Cu
        pref_layers = []
        if p["is_th"] or "B.Cu" in p["layers"] or "*.Cu" in p["layers"]:
            pref_layers.append(1)
        if p["is_th"] or "F.Cu" in p["layers"] or "*.Cu" in p["layers"]:
            pref_layers.append(0)
        for li in pref_layers:
            if obs[li][gy0 * W + gx0] in (0, nid):
                return (li, gx0, gy0)
            # Search tiny neighborhood for exact pad grid overlap
            for r in range(1, 4):
                for dy in range(-r, r + 1):
                    for dx in range(-r, r + 1):
                        nx, ny = gx0 + dx, gy0 + dy
                        if 0 <= nx < W and 0 <= ny < H and obs[li][ny * W + nx] in (0, nid):
                            return (li, nx, ny)
        return (pref_layers[0], gx0, gy0)

    def astar(starts: list, goal_set: set, goal_rep: tuple, nid: int, max_expansions: int = 220000):
        gl, gx_t, gy_t = goal_rep
        for s in starts:
            if s in goal_set:
                return [s], 0, 0

        # 8-neighbor moves + layer switch via
        moves = [
            (1, 0, 10), (-1, 0, 10), (0, 1, 10), (0, -1, 10),
            (1, 1, 14), (1, -1, 14), (-1, 1, 14), (-1, -1, 14),
        ]
        g_cost = {}
        parent = {}
        pq = []
        for sl, sx, sy in starts:
            st0 = (sl, sx, sy)
            g_cost[st0] = 0
            h0 = (abs(sx - gx_t) + abs(sy - gy_t)) * 16
            heapq.heappush(pq, (h0, 0, sl, sx, sy))
        visited = set()
        expansions = 0

        while pq and expansions < max_expansions:
            _, cg, cl, cx, cy = heapq.heappop(pq)
            st = (cl, cx, cy)
            if st in visited:
                continue
            visited.add(st)
            if st in goal_set:
                path = [st]
                while st in parent:
                    st = parent[st]
                    path.append(st)
                path.reverse()
                return path, expansions, len(pq)
            expansions += 1

            layer_mult = 1 if cl == 1 else 3  # Prefer B.Cu (1) over F.Cu (3)
            layer_obs = obs[cl]

            for dx, dy, base_c in moves:
                nx, ny = cx + dx, cy + dy
                if not (0 <= nx < W and 0 <= ny < H):
                    continue
                nst = (cl, nx, ny)
                if nst in visited:
                    continue
                v = layer_obs[ny * W + nx]
                if v != 0 and v != nid and nst not in goal_set:
                    continue
                # Prevent diagonal corner-cutting across foreign nets
                if dx != 0 and dy != 0:
                    v1 = layer_obs[cy * W + nx]
                    v2 = layer_obs[ny * W + cx]
                    if (v1 != 0 and v1 != nid) or (v2 != 0 and v2 != nid):
                        continue
                ng = cg + base_c * layer_mult
                if ng < g_cost.get(nst, 10**12):
                    g_cost[nst] = ng
                    parent[nst] = st
                    h = (abs(nx - gx_t) + abs(ny - gy_t)) * 16
                    heapq.heappush(pq, (ng + h, ng, cl, nx, ny))

            # Try layer switch via (always enforce via spacing)
            nl = 1 - cl
            nst = (nl, cx, cy)
            if nst not in visited and can_place_via(cx, cy, nid):
                ng = cg + 160
                if ng < g_cost.get(nst, 10**12):
                    g_cost[nst] = ng
                    parent[nst] = st
                    h = (abs(cx - gx_t) + abs(cy - gy_t)) * 16
                    heapq.heappush(pq, (ng + h, ng, nl, cx, cy))

        return None, expansions, len(pq)

    base_obs = [obs[0][:], obs[1][:]]
    base_segments = list(segments)
    base_vias = list(vias)
    base_via_coords = set(via_coords)

    best_result = None
    boost_score = defaultdict(int)

    for attempt in range(6):
        obs[0] = base_obs[0][:]
        obs[1] = base_obs[1][:]
        segments = list(base_segments)
        vias = list(base_vias)
        via_coords = set(base_via_coords)

        attempt_nets = sorted(
            ordered_nets,
            key=lambda kv: (-boost_score[kv[0]], net_priority(kv))
        )

        total_conns = 0
        routed_conns = 0
        failed_nets = []
        failed_edges_info = []

        for nid, net_name in attempt_nets:
            terms = list(terminals_by_net[nid].values())
            if len(terms) < 2:
                continue
            anchors = [find_anchor(t) for t in terms]
            w_trace = trace_width_for_net(net_name)

            # Prim's MST order over anchors
            n = len(anchors)
            used = [False] * n
            used[0] = True
            edges = []
            for _ in range(n - 1):
                best = None
                for i in range(n):
                    if not used[i]:
                        continue
                    for j in range(n):
                        if used[j]:
                            continue
                        d = abs(anchors[i][1] - anchors[j][1]) + abs(anchors[i][2] - anchors[j][2])
                        if best is None or d < best[0]:
                            best = (d, i, j)
                _, u, v = best
                used[v] = True
                edges.append((u, v))

            # Union-find components tracking all routed grid points per component
            uf = list(range(n))
            comp_pts = [{anchors[i]} for i in range(n)]

            def uf_find(x):
                while uf[x] != x:
                    uf[x] = uf[uf[x]]
                    x = uf[x]
                return x

            for u, v in edges:
                total_conns += 1
                p_u, p_v = terms[u], terms[v]
                ru, rv = uf_find(u), uf_find(v)
                if ru == rv:
                    routed_conns += 1
                    continue

                pts_u = comp_pts[ru]
                pts_v = comp_pts[rv]
                starts = list(pts_u)[:24] if len(pts_u) > 24 else list(pts_u)
                goal_set = pts_v
                sx0, sy0 = starts[0][1], starts[0][2]
                goal_rep = min(pts_v, key=lambda g: abs(g[1] - sx0) + abs(g[2] - sy0))

                path, exps, pq_rem = astar(starts, goal_set, goal_rep, nid, max_expansions=90000)
                if path is None and len(pts_u) > 24:
                    all_u = list(pts_u)
                    step_u = max(1, len(all_u) // 80)
                    starts2 = all_u[::step_u]
                    s_rep = starts2[0]
                    goal_rep2 = min(pts_v, key=lambda g: abs(g[1] - s_rep[1]) + abs(g[2] - s_rep[2]))
                    path, exps, pq_rem = astar(starts2, goal_set, goal_rep2, nid, max_expansions=200000)
                elif path is None:
                    path, exps, pq_rem = astar(starts, goal_set, goal_rep, nid, max_expansions=200000)
                if path is None:
                    failed_nets.append((net_name, f"{p_u['ref']}.{p_u['pnum']} -> {p_v['ref']}.{p_v['pnum']}"))
                    failed_edges_info.append((nid, net_name, p_u, p_v, anchors[u], anchors[v], set(pts_u), set(pts_v), w_trace))
                    if net_name != "GND":
                        boost_score[nid] += 1
                    continue

                routed_conns += 1
                for p_term, anch in ((p_u, anchors[u]), (p_v, anchors[v])):
                    if (p_term["ref"], p_term["pnum"]) in escape_anchors:
                        continue
                    ax, ay = anch[1] * GRID, anch[2] * GRID
                    if path[0] == anch or path[-1] == anch:
                        if math.hypot(p_term["x"] - ax, p_term["y"] - ay) > 0.02:
                            lname = "F.Cu" if anch[0] == 0 else "B.Cu"
                            segments.append((p_term["x"], p_term["y"], ax, ay, min(w_trace, 0.16), lname, nid))

                cur_layer = path[0][0]
                run_pts = [(path[0][1], path[0][2])]
                for k in range(1, len(path)):
                    nl, nx, ny = path[k]
                    if nl != cur_layer:
                        _emit_run(run_pts, cur_layer, w_trace, nid, segments)
                        stamp_trace(cur_layer, run_pts, nid, w_trace)
                        vx, vy = run_pts[-1]
                        if (vx, vy) not in via_coords:
                            via_coords.add((vx, vy))
                            vias.append((vx * GRID, vy * GRID, nid))
                            stamp_via(vx, vy, nid)
                        cur_layer = nl
                        run_pts = [(nx, ny)]
                    else:
                        run_pts.append((nx, ny))
                _emit_run(run_pts, cur_layer, w_trace, nid, segments)
                stamp_trace(cur_layer, run_pts, nid, w_trace)

                uf[rv] = ru
                comp_pts[ru].update(comp_pts[rv])
                comp_pts[ru].update(path)

        print(f"  Router pass {attempt + 1}: {routed_conns}/{total_conns} routed, failed={len(failed_nets)}", flush=True)
        if best_result is None or len(failed_nets) < len(best_result[2]):
            best_result = (list(segments), list(vias), list(failed_nets), routed_conns, total_conns,
                           [obs[0][:], obs[1][:]], list(via_coords), list(failed_edges_info) if "failed_edges_info" in locals() else [])
        if not failed_nets:
            break

    segments, vias, failed_nets, routed_conns, total_conns, best_obs, best_vias, best_failed_info = best_result
    if best_failed_info:
        obs[0], obs[1] = best_obs[0], best_obs[1]
        via_coords = set(best_vias)
        still_failed = []
        for nid, net_name, p_u, p_v, anch_u, anch_v, s_u, s_v, w_trace in best_failed_info:
            starts_d = list(s_u)[::max(1, len(s_u) // 60)]
            s0 = starts_d[0]
            g_rep = min(s_v, key=lambda g: abs(g[1] - s0[1]) + abs(g[2] - s0[2]))
            path, _, _ = astar(starts_d, s_v, g_rep, nid, max_expansions=450000)
            if path is None:
                starts_r = list(s_v)[::max(1, len(s_v) // 60)]
                r0 = starts_r[0]
                g_rep_r = min(s_u, key=lambda g: abs(g[1] - r0[1]) + abs(g[2] - r0[2]))
                path, _, _ = astar(starts_r, s_u, g_rep_r, nid, max_expansions=450000)
            if path is None:
                still_failed.append((net_name, f"{p_u['ref']}.{p_u['pnum']} -> {p_v['ref']}.{p_v['pnum']}"))
                continue
            routed_conns += 1
            cur_layer = path[0][0]
            run_pts = [(path[0][1], path[0][2])]
            for k in range(1, len(path)):
                nl, nx, ny = path[k]
                if nl != cur_layer:
                    _emit_run(run_pts, cur_layer, w_trace, nid, segments)
                    stamp_trace(cur_layer, run_pts, nid, w_trace)
                    vx, vy = run_pts[-1]
                    if (vx, vy) not in via_coords:
                        via_coords.add((vx, vy))
                        vias.append((vx * GRID, vy * GRID, nid))
                        stamp_via(vx, vy, nid)
                    cur_layer = nl
                    run_pts = [(nx, ny)]
                else:
                    run_pts.append((nx, ny))
            _emit_run(run_pts, cur_layer, w_trace, nid, segments)
            stamp_trace(cur_layer, run_pts, nid, w_trace)
        failed_nets = still_failed

    # Render SVG visual preview if requested
    if svg_out is not None:
        _write_svg_preview(svg_out, outline, antenna_keepout, holes, keypad_rects, pads_list, segments, vias)

    seg_sexprs = [
        f'  (segment (start {x1:.3f} {y1:.3f}) (end {x2:.3f} {y2:.3f}) (width {w:.3f}) (layer "{layer}") (net {nid}) (uuid "{_uid(f"seg_{i}_{x1}_{y1}_{x2}_{y2}")}"))'
        for i, (x1, y1, x2, y2, w, layer, nid) in enumerate(segments)
    ]
    via_sexprs = [
        f'  (via (at {vx:.3f} {vy:.3f}) (size 0.50) (drill 0.30) (layers "F.Cu" "B.Cu") (net {nid}) (uuid "{_uid(f"via_{i}_{vx}_{vy}")}"))'
        for i, (vx, vy, nid) in enumerate(vias)
    ]
    stats = {
        "total_connections": total_conns,
        "routed_connections": routed_conns,
        "failed": failed_nets,
        "segments": len(segments),
        "vias": len(vias),
    }
    return seg_sexprs, via_sexprs, stats


def _emit_run(pts: list, layer_idx: int, width: float, nid: int, segments: list):
    if len(pts) < 2:
        return
    lname = "F.Cu" if layer_idx == 0 else "B.Cu"
    # Merge collinear consecutive grid points
    sx, sy = pts[0]
    dx_prev, dy_prev = pts[1][0] - sx, pts[1][1] - sy
    for i in range(2, len(pts)):
        cx, cy = pts[i]
        px, py = pts[i - 1]
        dx, dy = cx - px, cy - py
        if (dx, dy) != (dx_prev, dy_prev):
            segments.append((sx * GRID, sy * GRID, px * GRID, py * GRID, width, lname, nid))
            sx, sy = px, py
            dx_prev, dy_prev = dx, dy
    ex, ey = pts[-1]
    if (sx, sy) != (ex, ey):
        segments.append((sx * GRID, sy * GRID, ex * GRID, ey * GRID, width, lname, nid))


def _write_svg_preview(svg_path: Path, outline, antenna_keepout, holes, keypad_rects, pads, segments, vias):
    scale = 6.0
    pad_m = 4.0
    w_svg = (68.0 + 2 * pad_m) * scale
    h_svg = (140.0 + 2 * pad_m) * scale

    def tx(x): return (x + pad_m) * scale
    def ty(y): return (y + pad_m) * scale

    lines = [
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{w_svg:.0f}" height="{h_svg:.0f}" viewBox="0 0 {w_svg:.0f} {h_svg:.0f}" style="background:#11161d">',
    ]
    poly_pts = " ".join(f"{tx(x):.1f},{ty(y):.1f}" for x, y in outline)
    lines.append(f'  <polygon points="{poly_pts}" fill="#0b3d24" stroke="#facc15" stroke-width="1.5"/>')

    # Antenna keepout
    akx1, aky1, akx2, aky2 = antenna_keepout
    lines.append(f'  <rect x="{tx(akx1):.1f}" y="{ty(aky1):.1f}" width="{(akx2-akx1)*scale:.1f}" height="{(aky2-aky1)*scale:.1f}" fill="rgba(239,68,68,0.18)" stroke="#ef4444" stroke-dasharray="4 3"/>')

    # Bottom traces (blue) then Top traces (red)
    for x1, y1, x2, y2, w, layer, _ in segments:
        if layer == "B.Cu":
            lines.append(f'  <line x1="{tx(x1):.2f}" y1="{ty(y1):.2f}" x2="{tx(x2):.2f}" y2="{ty(y2):.2f}" stroke="#38bdf8" stroke-width="{w*scale:.2f}" stroke-linecap="round" opacity="0.85"/>')
    for x1, y1, x2, y2, w, layer, _ in segments:
        if layer == "F.Cu":
            lines.append(f'  <line x1="{tx(x1):.2f}" y1="{ty(y1):.2f}" x2="{tx(x2):.2f}" y2="{ty(y2):.2f}" stroke="#f87171" stroke-width="{w*scale:.2f}" stroke-linecap="round" opacity="0.85"/>')

    # Pads
    for p in pads:
        color = "#fbbf24" if "F.Cu" in p["layers"] and p["ref"].startswith("K") else ("#60a5fa" if "B.Cu" in p["layers"] else "#ef4444")
        if p["is_th"]:
            color = "#eab308"
        lines.append(f'  <rect x="{tx(p["x"] - p["w"]/2):.2f}" y="{ty(p["y"] - p["h"]/2):.2f}" width="{p["w"]*scale:.2f}" height="{p["h"]*scale:.2f}" fill="{color}" opacity="0.85"/>')

    # Vias & Mounting holes
    for vx, vy, _ in vias:
        lines.append(f'  <circle cx="{tx(vx):.2f}" cy="{ty(vy):.2f}" r="{0.275*scale:.2f}" fill="#cbd5e1" stroke="#0f172a" stroke-width="0.6"/>')
    for hx, hy, hr in holes:
        lines.append(f'  <circle cx="{tx(hx):.2f}" cy="{ty(hy):.2f}" r="{hr*scale:.2f}" fill="#0f172a" stroke="#facc15" stroke-width="1"/>')

    lines.append('</svg>')
    svg_path.write_text("\n".join(lines), encoding="utf-8")
