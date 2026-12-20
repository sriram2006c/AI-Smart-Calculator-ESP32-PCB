#!/usr/bin/env python3
"""
Generate:
  1) manufacturing/fit_check_1to1_A4.pdf  (True 1:1 mm scale A4 printable mechanical fit template)
  2) manufacturing/pcb_preview.png        (High-res Top+Bottom routed PCB visualization)
"""

import math
import re
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.patches import Circle, Polygon, Rectangle

ROOT_DIR = Path(__file__).resolve().parent.parent
PCB_PATH = ROOT_DIR / "Smart_AI_Calculator.kicad_pcb"
OUT_PDF = ROOT_DIR / "manufacturing" / "fit_check_1to1_A4.pdf"
OUT_PNG = ROOT_DIR / "manufacturing" / "pcb_preview.png"

OUTLINE = [
    (4.0, 0.0), (64.0, 0.0), (64.0, 32.0), (68.0, 40.0), (68.0, 137.0),
    (65.0, 140.0), (3.0, 140.0), (0.0, 137.0), (0.0, 40.0), (4.0, 32.0),
]


def parse_pcb():
    txt = PCB_PATH.read_text(encoding="utf-8")
    segs = []
    for m in re.finditer(
        r'\(segment\s+\(start\s+([\d.-]+)\s+([\d.-]+)\)\s+\(end\s+([\d.-]+)\s+([\d.-]+)\)\s+\(width\s+([\d.-]+)\)\s+\(layer\s+"([^"]+)"\)\s+\(net\s+(\d+)\)',
        txt, re.S
    ):
        x1, y1, x2, y2, w, L, n = m.groups()
        segs.append((float(x1), float(y1), float(x2), float(y2), float(w), L, int(n)))

    vias = []
    for m in re.finditer(
        r'\(via\s+\(at\s+([\d.-]+)\s+([\d.-]+)\)\s+\(size\s+([\d.-]+)\)\s+\(drill\s+([\d.-]+)\)\s+\(layers\s+[^\)]+\)\s+\(net\s+(\d+)\)',
        txt, re.S
    ):
        x, y, s, _, n = m.groups()
        vias.append((float(x), float(y), float(s), int(n)))

    fps = []
    for blk in re.split(r"\n\t?\s*\(footprint\s+", txt)[1:]:
        m_hdr = re.match(
            r'"([^"]+)"\s+\(layer\s+"([^"]+)"\).*?\(at\s+([\d.-]+)\s+([\d.-]+)(?:\s+([\d.-]+))?\)',
            blk,
            re.S,
        )
        m_ref = re.search(r'\(property\s+"Reference"\s+"([^"]+)"', blk)
        m_val = re.search(r'\(property\s+"Value"\s+"([^"]+)"', blk)
        if not m_hdr:
            continue
        ref = m_ref.group(1) if m_ref else "?"
        val = m_val.group(1) if m_val else ""
        layer = m_hdr.group(2)
        fx, fy, fang = float(m_hdr.group(3)), float(m_hdr.group(4)), float(m_hdr.group(5) or 0.0)
        rad = math.radians(-fang)
        c, s = math.cos(rad), math.sin(rad)

        pads = []
        for pm in re.finditer(
            r'\(pad\s+"([^"]*)"\s+(\S+)\s+\S+\s+\(at\s+([\d.-]+)\s+([\d.-]+)(?:\s+[\d.-]+)?\)\s+\(size\s+([\d.-]+)\s+([\d.-]+)\)(?:\s+\(drill\s+([\d.-]+)\))?.*?\(layers\s+([^\)]+)\)',
            blk,
            re.S,
        ):
            lx, ly = float(pm.group(3)), float(pm.group(4))
            sx, sy = float(pm.group(5)), float(pm.group(6))
            if abs(fang % 180 - 90) < 1:
                sx, sy = sy, sx
            gx = fx + lx * c - ly * s
            gy = fy + lx * s + ly * c
            pads.append((gx, gy, sx, sy, pm.group(2), pm.group(7), pm.group(8)))
        fps.append((ref, val, layer, fx, fy, fang, pads))

    return segs, vias, fps


def make_fit_check_pdf(fps):
    # True A4 dimensions in inches: 210mm x 297mm
    fig = plt.figure(figsize=(210.0 / 25.4, 297.0 / 25.4), dpi=300)
    ax = fig.add_axes([0.0, 0.0, 1.0, 1.0])
    ax.set_xlim(0.0, 210.0)
    ax.set_ylim(297.0, 0.0)  # top-down mm
    ax.set_axis_off()

    ox, oy = 71.0, 68.0  # Center 68x140mm board on A4

    ax.text(105.0, 22.0, "Casio fx-991MS / JS-82MS ESP32-S3 PCB — 1:1 Mechanical Fit Template",
            ha="center", va="center", fontsize=12, fontweight="bold")
    ax.text(105.0, 29.0, "PRINT AT 100% / ACTUAL SIZE (Disable 'Fit to Page'). Verify 100 mm scale bars below with calipers.",
            ha="center", va="center", fontsize=8.5, color="#333333")

    # 100mm Horizontal Calibration Bar
    rx, ry = 55.0, 44.0
    ax.plot([rx, rx + 100.0], [ry, ry], color="black", lw=1.0)
    for mm in range(0, 101, 10):
        th = 3.0 if mm % 50 == 0 else 1.8
        ax.plot([rx + mm, rx + mm], [ry - th, ry + th], color="black", lw=0.8)
        if mm % 20 == 0:
            ax.text(rx + mm, ry - 4.5, f"{mm}", ha="center", va="bottom", fontsize=7)
    ax.text(rx + 104.0, ry, "100.0 mm", va="center", ha="left", fontsize=8, fontweight="bold")

    # 100mm Vertical Calibration Bar
    vx, vy = 32.0, 88.0
    ax.plot([vx, vx], [vy, vy + 100.0], color="black", lw=1.0)
    for mm in range(0, 101, 10):
        th = 3.0 if mm % 50 == 0 else 1.8
        ax.plot([vx - th, vx + th], [vy + mm, vy + mm], color="black", lw=0.8)
        if mm % 20 == 0:
            ax.text(vx - 4.5, vy + mm, f"{mm}", ha="right", va="center", fontsize=7)
    ax.text(vx, vy + 106.0, "100.0 mm", ha="center", va="top", fontsize=8, fontweight="bold")

    # Board Edge.Cuts outline
    pts = [(ox + x, oy + y) for x, y in OUTLINE]
    ax.add_patch(Polygon(pts, closed=True, fill=False, edgecolor="black", lw=1.2))

    # 2.42" SSD1309 OLED Active Area (55 x 27.5mm)
    ax.add_patch(Rectangle((ox + 6.5, oy + 8.0), 55.0, 27.5, fill=False, edgecolor="#0284c7", lw=0.8, ls="--"))
    ax.text(ox + 34.0, oy + 21.75, "2.42\" OLED ACTIVE AREA\n(55.0 x 27.5 mm)", ha="center", va="center", fontsize=6.5, color="#0284c7")

    # Antenna keepout reference
    ax.add_patch(Rectangle((ox + 38.0, oy + 0.2), 22.8, 11.3, fill=False, edgecolor="#dc2626", lw=0.6, ls=":"))
    ax.text(ox + 49.4, oy + 5.8, "ESP32 ANT\nKEEP-OUT", ha="center", va="center", fontsize=5, color="#dc2626")

    # Footprints: Holes, Keypad pads, OLED header, USB-C, Side switches
    for ref, val, layer, fx, fy, fang, pads in fps:
        if ref.startswith("H"):
            # Mounting hole 2.2mm + crosshair
            cx, cy = ox + fx, oy + fy
            ax.add_patch(Circle((cx, cy), 1.1, fill=False, edgecolor="#dc2626", lw=0.9))
            ax.plot([cx - 2.2, cx + 2.2], [cy, cy], color="#dc2626", lw=0.5)
            ax.plot([cx, cx], [cy - 2.2, cy + 2.2], color="#dc2626", lw=0.5)
            ax.text(cx, cy - 2.6, f"{ref} (2.2mm)", ha="center", va="bottom", fontsize=4.6, color="#dc2626")
        elif ref.startswith("K"):
            cx, cy = ox + fx, oy + fy
            ax.add_patch(Rectangle((cx - 2.6, cy - 2.1), 5.2, 4.2, facecolor="#fef3c7", edgecolor="#b45309", lw=0.5))
            ax.add_patch(Circle((cx, cy), 0.35, facecolor="black"))
            ax.text(cx, cy - 2.35, val, ha="center", va="bottom", fontsize=4.8, fontweight="bold", color="#111827")
        elif ref == "J5":
            for gx, gy, sx, sy, _, _, _ in pads:
                ax.add_patch(Circle((ox + gx, oy + gy), 0.5, fill=False, edgecolor="black", lw=0.7))
            ax.text(ox + fx, oy + fy - 1.8, "J5 OLED 7P", ha="center", va="bottom", fontsize=5)
        elif ref == "J1":
            ax.add_patch(Rectangle((ox + fx - 4.47, oy + fy - 3.65), 8.94, 7.3, fill=False, edgecolor="#6b7280", lw=0.6, ls="--"))
            ax.text(ox + fx, oy + fy + 1.0, "USB-C (B.Cu)", ha="center", va="center", fontsize=5, color="#374151")
        elif ref in ("SW1", "SW2", "SW3"):
            ax.add_patch(Rectangle((ox + fx - 1.5, oy + fy - 2.5), 3.0, 5.0, fill=False, edgecolor="#6b7280", lw=0.6, ls="--"))
            ax.text(ox - 2.0, oy + fy, ref, ha="right", va="center", fontsize=5.2, color="#374151")

    ax.text(105.0, 232.0,
            "Board Outline: 68.0 x 140.0 mm (1.2 mm thick, ENIG finish) | Key Count: 50 | Screws: 4x M2.0 (2.2 mm)\n"
            "Adjust coordinates in scripts/generate_kicad.py if any pad or screw boss differs on your shell.",
            ha="center", va="center", fontsize=8, color="#374151")

    fig.savefig(OUT_PDF, format="pdf", dpi=300)
    plt.close(fig)


def make_pcb_preview_png(segs, vias, fps):
    fig, ax = plt.subplots(figsize=(6.8, 12.2), dpi=220)
    fig.patch.set_facecolor("#0f172a")
    ax.set_facecolor("#0f172a")
    ax.set_xlim(-3.0, 71.0)
    ax.set_ylim(143.0, -3.0)
    ax.set_aspect("equal")
    ax.set_axis_off()

    # Board substrate & Edge.Cuts
    ax.add_patch(Polygon(OUTLINE, closed=True, facecolor="#064e3b", edgecolor="#facc15", lw=1.4, zorder=1))

    # Antenna keepout
    ax.add_patch(Rectangle((38.0, 0.2), 22.8, 11.3, facecolor="#ef444425", edgecolor="#ef4444", lw=0.9, ls="--", zorder=2))
    ax.text(49.4, 5.5, "ANTENNA\nKEEPOUT", ha="center", va="center", fontsize=6, color="#fca5a5", zorder=10)

    # Bottom traces (cyan) then Top traces (coral)
    for x1, y1, x2, y2, w, L, _ in segs:
        col, zo = ("#38bdf8", 3) if L == "B.Cu" else ("#f87171", 4)
        ax.plot([x1, x2], [y1, y2], color=col, lw=w * 4.5, solid_capstyle="round", alpha=0.85, zorder=zo)

    # Pads
    for ref, val, layer, fx, fy, fang, pads in fps:
        if ref.startswith("H"):
            ax.add_patch(Circle((fx, fy), 1.1, facecolor="#0f172a", edgecolor="#facc15", lw=1.0, zorder=8))
            continue
        for gx, gy, sx, sy, ptype, _, layers in pads:
            if ref.startswith("K"):
                col, zo = "#fbbf24", 6
            elif ptype == "thru_hole":
                col, zo = "#eab308", 7
            elif "B.Cu" in layers:
                col, zo = "#60a5fa", 5
            else:
                col, zo = "#ef4444", 6
            ax.add_patch(Rectangle((gx - sx / 2, gy - sy / 2), sx, sy, facecolor=col, edgecolor="none", alpha=0.9, zorder=zo))

    # Vias
    for vx, vy, vsz, _ in vias:
        ax.add_patch(Circle((vx, vy), vsz / 2, facecolor="#e2e8f0", edgecolor="#0f172a", lw=0.4, zorder=9))

    ax.set_title("Casio fx-991MS / JS-82MS ESP32-S3 PCB (Top + Bottom Routed)", color="#f8fafc", fontsize=10, pad=8)
    fig.tight_layout(pad=0.3)
    fig.savefig(OUT_PNG, dpi=220, facecolor=fig.get_facecolor())
    plt.close(fig)


def main():
    segs, vias, fps = parse_pcb()
    make_fit_check_pdf(fps)
    make_pcb_preview_png(segs, vias, fps)
    print(f"Generated {OUT_PDF} and {OUT_PNG}")


if __name__ == "__main__":
    main()
