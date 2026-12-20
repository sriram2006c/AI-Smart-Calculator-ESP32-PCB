#!/usr/bin/env python3
"""
Generate a complete KiCad 8 project for the Casio fx-991MS / JS-82MS ESP32-S3 Smart Calculator PCB.

Generates:
  - Smart_AI_Calculator.kicad_pro  (KiCad 8 project + design rules)
  - Smart_AI_Calculator.kicad_sch  (Full schematic with lib_symbols, wiring, power flags)
  - Smart_AI_Calculator.kicad_pcb  (2-layer PCB: F.Cu ENIG keypad + OLED, B.Cu all SMDs, keep-outs)
  - manufacturing/bom_jlcpcb.csv   (JLCPCB PCBA BOM with LCSC part numbers)
  - manufacturing/cpl_jlcpcb.csv   (JLCPCB Pick-and-Place CPL)
"""

import csv
import json
import math
import os
import uuid
from pathlib import Path

from router import route_pcb

ROOT_DIR = Path(__file__).resolve().parent.parent
PROJECT_NAME = "Smart_AI_Calculator"

NS = uuid.UUID("8b4d13b8-e953-44f4-8730-71b00cc27bf4")


def uid(key: str) -> str:
    return str(uuid.uuid5(NS, key))


ROOT_SCH_UUID = uid("root_schematic_sheet")


# ---------------------------------------------------------------------------
# 1. Mechanical & Pin Mapping Definitions
# ---------------------------------------------------------------------------

# 50 keys matching Casio fx-991MS / JS-82MS physical layout (7 rows x 8 cols on MCP23017)
# Rows: R0..R6 -> MCP23017 GPA0..GPA6
# Cols: C0..C7 -> MCP23017 GPB0..GPB7
KEYPAD_KEYS = [
    # Top Control + 4-way REPLAY (y ~ 47..57 mm)
    ("K1",  "SHIFT", 10.0, 48.5, 0, 0),
    ("K2",  "ALPHA", 20.0, 48.5, 0, 1),
    ("K3",  "UP",    34.0, 46.5, 0, 2),
    ("K4",  "DOWN",  34.0, 56.5, 0, 3),
    ("K5",  "LEFT",  27.5, 51.5, 0, 4),
    ("K6",  "RIGHT", 40.5, 51.5, 0, 5),
    ("K7",  "MODE",  48.0, 48.5, 0, 6),
    ("K8",  "ON",    58.0, 48.5, 0, 7),

    # Row 1 split around REPLAY (y = 58.5 mm)
    ("K9",  "x^-1",  10.0, 58.5, 1, 0),
    ("K10", "nCr",   20.0, 58.5, 1, 1),
    ("K11", "Pol(",  48.0, 58.5, 1, 6),
    ("K12", "x^3",   58.0, 58.5, 1, 7),

    # Row 2 (6 scientific keys, y = 68.0 mm)
    ("K13", "ab/c",   9.0, 68.0, 1, 2),
    ("K14", "SQRT",  19.0, 68.0, 1, 3),
    ("K15", "x^2",   29.0, 68.0, 1, 4),
    ("K16", "^",     39.0, 68.0, 1, 5),
    ("K17", "log",   49.0, 68.0, 2, 0),
    ("K18", "ln",    59.0, 68.0, 2, 1),

    # Row 3 (6 scientific keys, y = 77.5 mm)
    ("K19", "(-)",    9.0, 77.5, 2, 2),
    ("K20", "DMS",   19.0, 77.5, 2, 3),
    ("K21", "hyp",   29.0, 77.5, 2, 4),
    ("K22", "sin",   39.0, 77.5, 2, 5),
    ("K23", "cos",   49.0, 77.5, 2, 6),
    ("K24", "tan",   59.0, 77.5, 2, 7),

    # Row 4 (6 scientific keys, y = 87.0 mm)
    ("K25", "RCL",    9.0, 87.0, 3, 0),
    ("K26", "ENG",   19.0, 87.0, 3, 1),
    ("K27", "(",     29.0, 87.0, 3, 2),
    ("K28", ")",     39.0, 87.0, 3, 3),
    ("K29", ",",     49.0, 87.0, 3, 4),
    ("K30", "M+",    59.0, 87.0, 3, 5),

    # Row 5 (Numeric row 1: 7 8 9 DEL AC, y = 98.0 mm)
    ("K31", "7",     10.0, 98.0, 3, 6),
    ("K32", "8",     22.0, 98.0, 3, 7),
    ("K33", "9",     34.0, 98.0, 4, 0),
    ("K34", "DEL",   46.0, 98.0, 4, 1),
    ("K35", "AC",    58.0, 98.0, 4, 2),

    # Row 6 (Numeric row 2: 4 5 6 * /, y = 107.5 mm)
    ("K36", "4",     10.0, 107.5, 4, 3),
    ("K37", "5",     22.0, 107.5, 4, 4),
    ("K38", "6",     34.0, 107.5, 4, 5),
    ("K39", "MUL",   46.0, 107.5, 4, 6),
    ("K40", "DIV",   58.0, 107.5, 4, 7),

    # Row 7 (Numeric row 3: 1 2 3 + -, y = 117.0 mm)
    ("K41", "1",     10.0, 117.0, 5, 0),
    ("K42", "2",     22.0, 117.0, 5, 1),
    ("K43", "3",     34.0, 117.0, 5, 2),
    ("K44", "ADD",   46.0, 117.0, 5, 3),
    ("K45", "SUB",   58.0, 117.0, 5, 4),

    # Row 8 (Numeric row 4: 0 . EXP Ans =, y = 126.5 mm)
    ("K46", "0",     10.0, 126.5, 6, 0),
    ("K47", "DOT",   22.0, 126.5, 6, 1),
    ("K48", "EXP",   34.0, 126.5, 6, 2),
    ("K49", "Ans",   46.0, 126.5, 6, 3),
    ("K50", "EQ",    58.0, 126.5, 6, 4),
]

# ESP32-S3-WROOM-1-N16R8 complete 41-pin net assignment
ESP32_PINS = [
    ("1",  "GND",  "GND"),
    ("2",  "3V3",  "+3V3"),
    ("3",  "EN",   "ESP_EN"),
    ("4",  "IO4",  "CAM_SIOD"),
    ("5",  "IO5",  "CAM_SIOC"),
    ("6",  "IO6",  "CAM_VSYNC"),
    ("7",  "IO7",  "CAM_HREF"),
    ("8",  "IO15", "CAM_XCLK"),
    ("9",  "IO16", "CAM_Y9"),
    ("10", "IO17", "CAM_Y8"),
    ("11", "IO18", "CAM_Y7"),
    ("12", "IO8",  "CAM_Y6"),
    ("13", "IO19", "USB_D_N"),
    ("14", "IO20", "USB_D_P"),
    ("15", "IO3",  "BAT_ADC"),
    ("16", "IO46", "NC"),
    ("17", "IO9",  "CAM_Y2"),
    ("18", "IO10", "CAM_Y3"),
    ("19", "IO11", "CAM_Y4"),
    ("20", "IO12", "CAM_Y5"),
    ("21", "IO13", "CAM_PCLK"),
    ("22", "IO14", "OLED_CS"),
    ("23", "IO21", "OLED_RES"),
    ("24", "IO47", "NC"),
    ("25", "IO48", "NC"),
    ("26", "IO45", "NC"),
    ("27", "IO0",  "ESP_BOOT"),
    ("28", "IO35", "NC"),  # Reserved internally for Octal PSRAM
    ("29", "IO36", "NC"),  # Reserved internally for Octal PSRAM
    ("30", "IO37", "NC"),  # Reserved internally for Octal PSRAM
    ("31", "IO38", "OLED_SCK"),
    ("32", "IO39", "OLED_MOSI"),
    ("33", "IO40", "OLED_DC"),
    ("34", "IO41", "CAM_PWDN"),
    ("35", "IO42", "KEY_INTA"),
    ("36", "RXD0", "UART_RX"),
    ("37", "TXD0", "UART_TX"),
    ("38", "IO2",  "I2C_SCL"),
    ("39", "IO1",  "I2C_SDA"),
    ("40", "GND",  "GND"),
    ("41", "EPAD", "GND"),
]

# 24-Pin 0.5mm Bottom-Contact OV2640 FPC Pinout
OV2640_PINS = [
    ("1",  "STROBE", "NC"),
    ("2",  "AGND",   "GND"),
    ("3",  "SIOD",   "CAM_SIOD"),
    ("4",  "AVDD",   "+2V8"),
    ("5",  "SIOC",   "CAM_SIOC"),
    ("6",  "RESETB", "CAM_RESET"),
    ("7",  "VSYNC",  "CAM_VSYNC"),
    ("8",  "PWDN",   "CAM_PWDN"),
    ("9",  "HREF",   "CAM_HREF"),
    ("10", "DVDD",   "+1V2"),
    ("11", "DOVDD",  "+3V3"),
    ("12", "Y9",     "CAM_Y9"),
    ("13", "XCLK",   "CAM_XCLK"),
    ("14", "Y8",     "CAM_Y8"),
    ("15", "DGND",   "GND"),
    ("16", "Y7",     "CAM_Y7"),
    ("17", "PCLK",   "CAM_PCLK"),
    ("18", "Y6",     "CAM_Y6"),
    ("19", "Y2",     "CAM_Y2"),
    ("20", "Y5",     "CAM_Y5"),
    ("21", "Y3",     "CAM_Y3"),
    ("22", "Y4",     "CAM_Y4"),
    ("23", "Y1",     "NC"),
    ("24", "Y0",     "NC"),
    ("25", "SHIELD1","GND"),
    ("26", "SHIELD2","GND"),
]


# ---------------------------------------------------------------------------
# 2. KiCad Project File (.kicad_pro)
# ---------------------------------------------------------------------------

def generate_kicad_pro() -> str:
    pro = {
        "board": {
            "3dviewports": [],
            "design_settings": {
                "defaults": {
                    "board_outline_line_width": 0.1,
                    "copper_line_width": 0.2,
                    "copper_text_italic": False,
                    "copper_text_size_h": 1.0,
                    "copper_text_size_v": 1.0,
                    "copper_text_thickness": 0.15,
                    "copper_text_upright": False,
                    "courtyard_line_width": 0.05,
                    "dimension_precision": 4,
                    "dimension_units": 3,
                    "dimensions": {
                        "arrow_length": 1270000,
                        "extension_offset": 500000,
                        "keep_text_aligned": True,
                        "suppress_zeroes": False,
                        "text_position": 0,
                        "units_format": 1,
                    },
                    "fab_line_width": 0.1,
                    "fab_text_italic": False,
                    "fab_text_size_h": 1.0,
                    "fab_text_size_v": 1.0,
                    "fab_text_thickness": 0.15,
                    "fab_text_upright": False,
                    "other_line_width": 0.1,
                    "other_text_italic": False,
                    "other_text_size_h": 1.0,
                    "other_text_size_v": 1.0,
                    "other_text_thickness": 0.15,
                    "other_text_upright": False,
                    "pads": {
                        "drill": 0.3,
                        "height": 0.6,
                        "width": 0.6,
                    },
                    "silk_line_width": 0.12,
                    "silk_text_italic": False,
                    "silk_text_size_h": 1.0,
                    "silk_text_size_v": 1.0,
                    "silk_text_thickness": 0.15,
                    "silk_text_upright": False,
                    "zones": {
                        "min_clearance": 0.2,
                    },
                },
                "diff_pair_dimensions": [],
                "drc_exclusions": [],
                "rules": {
                    "min_clearance": 0.15,
                    "min_connection": 0.0,
                    "min_copper_edge_clearance": 0.3,
                    "min_hole_clearance": 0.25,
                    "min_hole_to_hole": 0.25,
                    "min_microvia_diameter": 0.2,
                    "min_microvia_drill": 0.1,
                    "min_resolved_spokes": 2,
                    "min_silk_clearance": 0.0,
                    "min_text_height": 0.8,
                    "min_text_thickness": 0.12,
                    "min_through_hole_diameter": 0.3,
                    "min_track_width": 0.15,
                    "min_via_annular_width": 0.1,
                    "min_via_diameter": 0.5,
                    "solder_mask_clearance": 0.05,
                    "solder_mask_min_width": 0.08,
                    "solder_mask_to_copper_clearance": 0.0,
                    "use_height_for_length_calcs": True,
                },
                "track_widths": [0.0, 0.15, 0.25, 0.4, 0.6],
                "via_dimensions": [
                    {"diameter": 0.0, "drill": 0.0},
                    {"diameter": 0.6, "drill": 0.3},
                    {"diameter": 0.8, "drill": 0.4},
                ],
            },
            "layer_presets": [],
            "viewports": [],
        },
        "boards": [],
        "cvpcb": {"equivalence_files": []},
        "libraries": {"pinned_footprint_libs": [], "pinned_symbol_libs": []},
        "meta": {"filename": f"{PROJECT_NAME}.kicad_pro", "version": 1},
        "net_settings": {
            "classes": [
                {
                    "bus_width": 12,
                    "clearance": 0.15,
                    "diff_pair_gap": 0.15,
                    "diff_pair_via_gap": 0.25,
                    "diff_pair_width": 0.2,
                    "line_style": 0,
                    "microvia_diameter": 0.3,
                    "microvia_drill": 0.1,
                    "name": "Default",
                    "pcb_color": "rgba(0, 0, 0, 0.000)",
                    "schematic_color": "rgba(0, 0, 0, 0.000)",
                    "track_width": 0.2,
                    "via_diameter": 0.6,
                    "via_drill": 0.3,
                    "wire_width": 6,
                },
                {
                    "bus_width": 12,
                    "clearance": 0.15,
                    "diff_pair_gap": 0.15,
                    "diff_pair_via_gap": 0.25,
                    "diff_pair_width": 0.2,
                    "line_style": 0,
                    "microvia_diameter": 0.3,
                    "microvia_drill": 0.1,
                    "name": "Power",
                    "pcb_color": "rgba(0, 0, 0, 0.000)",
                    "schematic_color": "rgba(0, 0, 0, 0.000)",
                    "track_width": 0.25,
                    "via_diameter": 0.6,
                    "via_drill": 0.3,
                    "wire_width": 6,
                },
            ],
            "meta": {"version": 3},
            "net_colors": None,
            "netclass_assignments": None,
            "netclass_patterns": [
                {"netclass": "Power", "pattern": "+*"},
                {"netclass": "Power", "pattern": "GND"},
                {"netclass": "Power", "pattern": "VBAT"},
                {"netclass": "Power", "pattern": "VSYS"},
            ],
        },
        "pcbnew": {
            "last_paths": {
                "gencad": "", "idf": "", "netlist": "",
                "plot": "", "pos_files": "", "specctra_dsn": "",
                "step": "", "svg": "", "vrml": "",
            },
            "page_layout_descr_file": "",
        },
        "schematic": {
            "annotate_start_num": 0,
            "drawing": {
                "dashed_lines_dash_length_ratio": 12.0,
                "dashed_lines_gap_length_ratio": 3.0,
                "default_line_thickness": 6.0,
                "default_text_size": 50.0,
                "field_names": [],
                "intersheets_ref_own_page": False,
                "intersheets_ref_prefix": "",
                "intersheets_ref_short": False,
                "intersheets_ref_show": False,
                "intersheets_ref_suffix": "",
                "junction_size_choice": 3,
                "label_size_ratio": 0.375,
                "operating_point_overlay_i_precision": 3,
                "operating_point_overlay_i_range": "~A",
                "operating_point_overlay_v_precision": 3,
                "operating_point_overlay_v_range": "~V",
                "overbar_offset_ratio": 1.23,
                "pin_symbol_size": 25.0,
                "text_offset_ratio": 0.15,
            },
            "legacy_lib_dir": "",
            "meta": {"version": 1},
            "net_format_name": "",
            "page_layout_descr_file": "",
            "plot_directory": "",
            "spice_current_sheet_as_root": False,
            "spice_external_command": "spice \"%I\"",
            "spice_model_current_sheet_as_root": True,
            "spice_save_all_currents": False,
            "spice_save_all_voltages": False,
            "subpart_first_id": 65,
            "subpart_id_separator": 0,
        },
        "sheets": [[ROOT_SCH_UUID, "Root"]],
        "text_variables": {},
    }
    return json.dumps(pro, indent=2)


# ---------------------------------------------------------------------------
# 3. KiCad Schematic Generator (.kicad_sch)
# ---------------------------------------------------------------------------

def _sch_prop(name: str, val: str, x: float, y: float, hide: bool = False, size: float = 1.27) -> str:
    hide_str = " (hide yes)" if hide else ""
    return (
        f'    (property "{name}" "{val}" (at {x:.2f} {y:.2f} 0)\n'
        f'      (effects (font (size {size:.2f} {size:.2f})){hide_str})\n'
        f'    )'
    )


def _lib_sym_2pin(lib_id: str, ref_prefix: str, val: str, body_sexpr: str,
                  pin1_name: str = "~", pin2_name: str = "~",
                  pin1_type: str = "passive", pin2_type: str = "passive",
                  horizontal: bool = False) -> str:
    short = lib_id.split(":")[1]
    if horizontal:
        p1 = f'(pin {pin1_type} line (at -5.08 0 0) (length 2.54) (name "{pin1_name}" (effects (font (size 1.0 1.0)))) (number "1" (effects (font (size 1.0 1.0)))))'
        p2 = f'(pin {pin2_type} line (at 5.08 0 180) (length 2.54) (name "{pin2_name}" (effects (font (size 1.0 1.0)))) (number "2" (effects (font (size 1.0 1.0)))))'
    else:
        p1 = f'(pin {pin1_type} line (at 0 3.81 270) (length 1.27) (name "{pin1_name}" (effects (font (size 1.0 1.0)))) (number "1" (effects (font (size 1.0 1.0)))))'
        p2 = f'(pin {pin2_type} line (at 0 -3.81 90) (length 1.27) (name "{pin2_name}" (effects (font (size 1.0 1.0)))) (number "2" (effects (font (size 1.0 1.0)))))'
    return (
        f'    (symbol "{lib_id}" (pin_numbers (hide yes)) (pin_names (offset 0.254) (hide yes)) (exclude_from_sim no) (in_bom yes) (on_board yes)\n'
        f'      (property "Reference" "{ref_prefix}" (at 2.0 1.5 0) (effects (font (size 1.27 1.27)) (justify left)))\n'
        f'      (property "Value" "{val}" (at 2.0 -1.5 0) (effects (font (size 1.27 1.27)) (justify left)))\n'
        f'      (property "Footprint" "" (at 0 0 0) (effects (font (size 1.27 1.27)) (hide yes)))\n'
        f'      (property "Datasheet" "" (at 0 0 0) (effects (font (size 1.27 1.27)) (hide yes)))\n'
        f'      (symbol "{short}_0_1"\n'
        f'        {body_sexpr}\n'
        f'      )\n'
        f'      (symbol "{short}_1_1"\n'
        f'        {p1}\n'
        f'        {p2}\n'
        f'      )\n'
        f'    )'
    )


def _lib_sym_ic(lib_id: str, ref_prefix: str, val: str, left_pins: list, right_pins: list,
                width: float = 15.24) -> str:
    """Create a clean dual-sided rectangular IC symbol with exact pin numbers and names."""
    short = lib_id.split(":")[1]
    n_rows = max(len(left_pins), len(right_pins), 1)
    pitch = 2.54
    half_h = ((n_rows - 1) * pitch) / 2.0 + 2.54
    half_w = width / 2.0
    pin_len = 2.54

    pins_sexpr = []
    for idx, (pnum, pname, ptype) in enumerate(left_pins):
        py = half_h - 2.54 - idx * pitch
        pins_sexpr.append(
            f'        (pin {ptype} line (at {-(half_w + pin_len):.2f} {py:.2f} 0) (length {pin_len:.2f}) '
            f'(name "{pname}" (effects (font (size 1.0 1.0)))) '
            f'(number "{pnum}" (effects (font (size 1.0 1.0)))))'
        )
    for idx, (pnum, pname, ptype) in enumerate(right_pins):
        py = half_h - 2.54 - idx * pitch
        pins_sexpr.append(
            f'        (pin {ptype} line (at {(half_w + pin_len):.2f} {py:.2f} 180) (length {pin_len:.2f}) '
            f'(name "{pname}" (effects (font (size 1.0 1.0)))) '
            f'(number "{pnum}" (effects (font (size 1.0 1.0)))))'
        )

    return (
        f'    (symbol "{lib_id}" (pin_names (offset 1.016)) (exclude_from_sim no) (in_bom yes) (on_board yes)\n'
        f'      (property "Reference" "{ref_prefix}" (at {-half_w:.2f} {half_h + 1.5:.2f} 0) (effects (font (size 1.27 1.27)) (justify left)))\n'
        f'      (property "Value" "{val}" (at {-half_w:.2f} {-half_h - 1.5:.2f} 0) (effects (font (size 1.27 1.27)) (justify left)))\n'
        f'      (property "Footprint" "" (at 0 0 0) (effects (font (size 1.27 1.27)) (hide yes)))\n'
        f'      (property "Datasheet" "" (at 0 0 0) (effects (font (size 1.27 1.27)) (hide yes)))\n'
        f'      (symbol "{short}_0_1"\n'
        f'        (rectangle (start {-half_w:.2f} {half_h:.2f}) (end {half_w:.2f} {-half_h:.2f}) (stroke (width 0.254) (type default)) (fill (type background)))\n'
        f'      )\n'
        f'      (symbol "{short}_1_1"\n'
        + "\n".join(pins_sexpr) + "\n"
        f'      )\n'
        f'    )'
    )


def _lib_sym_power(lib_id: str, net_name: str, is_gnd: bool = False) -> str:
    short = lib_id.split(":")[1]
    if is_gnd:
        geom = (
            '(polyline (pts (xy 0 0) (xy 0 -1.27) (xy 1.27 -1.27) (xy 0 -2.54) (xy -1.27 -1.27) (xy 0 -1.27)) '
            '(stroke (width 0) (type default)) (fill (type none)))'
        )
        pin_angle = 90
        val_y = -3.8
    else:
        geom = (
            '(polyline (pts (xy -0.762 1.27) (xy 0 2.54)) (stroke (width 0) (type default)) (fill (type none)))\n'
            '        (polyline (pts (xy 0.762 1.27) (xy 0 2.54)) (stroke (width 0) (type default)) (fill (type none)))\n'
            '        (polyline (pts (xy 0 0) (xy 0 2.54)) (stroke (width 0) (type default)) (fill (type none)))'
        )
        pin_angle = 270
        val_y = 3.5
    return (
        f'    (symbol "{lib_id}" (power) (pin_numbers (hide yes)) (pin_names (offset 0) (hide yes)) (exclude_from_sim no) (in_bom yes) (on_board yes)\n'
        f'      (property "Reference" "#PWR" (at 0 -3.81 0) (effects (font (size 1.27 1.27)) (hide yes)))\n'
        f'      (property "Value" "{net_name}" (at 0 {val_y:.2f} 0) (effects (font (size 1.27 1.27))))\n'
        f'      (property "Footprint" "" (at 0 0 0) (effects (font (size 1.27 1.27)) (hide yes)))\n'
        f'      (property "Datasheet" "" (at 0 0 0) (effects (font (size 1.27 1.27)) (hide yes)))\n'
        f'      (symbol "{short}_0_1"\n'
        f'        {geom}\n'
        f'      )\n'
        f'      (symbol "{short}_1_1"\n'
        f'        (pin power_in line (at 0 0 {pin_angle}) (length 0) (name "{net_name}" (effects (font (size 1.27 1.27)))) (number "1" (effects (font (size 1.27 1.27)))))\n'
        f'      )\n'
        f'    )'
    )


def _lib_sym_pwr_flag() -> str:
    return (
        '    (symbol "power:PWR_FLAG" (power) (pin_numbers (hide yes)) (pin_names (offset 0) (hide yes)) (exclude_from_sim no) (in_bom yes) (on_board yes)\n'
        '      (property "Reference" "#FLG" (at 0 1.905 0) (effects (font (size 1.27 1.27)) (hide yes)))\n'
        '      (property "Value" "PWR_FLAG" (at 0 3.81 0) (effects (font (size 1.27 1.27))))\n'
        '      (property "Footprint" "" (at 0 0 0) (effects (font (size 1.27 1.27)) (hide yes)))\n'
        '      (property "Datasheet" "" (at 0 0 0) (effects (font (size 1.27 1.27)) (hide yes)))\n'
        '      (symbol "PWR_FLAG_0_1"\n'
        '        (polyline (pts (xy 0 0) (xy 0 1.016) (xy -0.635 1.778) (xy 0 2.54) (xy 0.635 1.778) (xy 0 1.016)) (stroke (width 0) (type default)) (fill (type none)))\n'
        '      )\n'
        '      (symbol "PWR_FLAG_1_1"\n'
        '        (pin power_out line (at 0 0 90) (length 0) (name "pwr" (effects (font (size 1.27 1.27)))) (number "1" (effects (font (size 1.27 1.27)))))\n'
        '      )\n'
        '    )'
    )


class SchematicBuilder:
    def __init__(self):
        self.items = []
        self.pwr_idx = 1
        self.flg_idx = 1

    def add_wire(self, x1: float, y1: float, x2: float, y2: float):
        if abs(x1 - x2) < 1e-4 and abs(y1 - y2) < 1e-4:
            return
        self.items.append(
            f'  (wire (pts (xy {x1:.2f} {y1:.2f}) (xy {x2:.2f} {y2:.2f}))\n'
            f'    (stroke (width 0) (type default))\n'
            f'    (uuid "{uid(f"w_{len(self.items)}_{x1}_{y1}_{x2}_{y2}")}")\n'
            f'  )'
        )

    def add_label(self, name: str, x: float, y: float, angle: int = 0):
        just = "right" if angle == 180 else "left"
        self.items.append(
            f'  (global_label "{name}" (shape bidirectional) (at {x:.2f} {y:.2f} {angle}) (fields_autoplaced yes)\n'
            f'    (effects (font (size 1.0 1.0)) (justify {just}))\n'
            f'    (uuid "{uid(f"lbl_{len(self.items)}_{name}_{x}_{y}")}")\n'
            f'  )'
        )

    def add_nc(self, x: float, y: float):
        self.items.append(
            f'  (no_connect (at {x:.2f} {y:.2f}) (uuid "{uid(f"nc_{len(self.items)}_{x}_{y}")}"))'
        )

    def add_text(self, text: str, x: float, y: float, size: float = 2.54):
        self.items.append(
            f'  (text "{text}" (exclude_from_sim no) (at {x:.2f} {y:.2f} 0)\n'
            f'    (effects (font (size {size:.2f} {size:.2f}) bold) (justify left))\n'
            f'    (uuid "{uid(f"txt_{len(self.items)}_{x}_{y}")}")\n'
            f'  )'
        )

    def add_symbol(self, lib_id: str, ref: str, val: str, footprint: str,
                   x: float, y: float, pins: list, angle: int = 0,
                   in_bom: str = "yes", on_board: str = "yes"):
        u = uid(f"sym_{ref}_{x}_{y}")
        props = [
            _sch_prop("Reference", ref, x, y - 3.5, hide=ref.startswith("#")),
            _sch_prop("Value", val, x, y + 3.5, hide=False),
            _sch_prop("Footprint", footprint, x, y, hide=True),
            _sch_prop("Datasheet", "", x, y, hide=True),
        ]
        pin_lines = [f'    (pin "{p}" (uuid "{uid(f"{ref}_p_{p}")}"))' for p in pins]
        self.items.append(
            f'  (symbol (lib_id "{lib_id}") (at {x:.2f} {y:.2f} {angle}) (unit 1)\n'
            f'    (exclude_from_sim no) (in_bom {in_bom}) (on_board {on_board}) (dnp no) (fields_autoplaced yes)\n'
            f'    (uuid "{u}")\n'
            + "\n".join(props) + "\n"
            + "\n".join(pin_lines) + "\n"
            f'    (instances\n'
            f'      (project "{PROJECT_NAME}"\n'
            f'        (path "/{ROOT_SCH_UUID}"\n'
            f'          (reference "{ref}")\n'
            f'          (unit 1)\n'
            f'        )\n'
            f'      )\n'
            f'    )\n'
            f'  )'
        )

    def add_power(self, net: str, x: float, y: float):
        ref = f"#PWR{self.pwr_idx:03d}"
        self.pwr_idx += 1
        self.add_symbol(f"power:{net}", ref, net, "", x, y, ["1"], in_bom="no", on_board="no")

    def add_pwr_flag(self, x: float, y: float):
        ref = f"#FLG{self.flg_idx:03d}"
        self.flg_idx += 1
        self.add_symbol("power:PWR_FLAG", ref, "PWR_FLAG", "", x, y, ["1"], in_bom="no", on_board="no")

    def wire_ic_pins(self, cx: float, cy: float, left_pins: list, right_pins: list, width: float):
        n_rows = max(len(left_pins), len(right_pins), 1)
        pitch = 2.54
        half_h = ((n_rows - 1) * pitch) / 2.0 + 2.54
        half_w = width / 2.0
        pin_len = 2.54
        stub = 5.08

        for idx, (pnum, pname, ptype, net) in enumerate(left_pins):
            # In KiCad schematic, symbol +Y is UP, sheet +Y is DOWN, so symbol py -> sheet cy - py
            py = half_h - 2.54 - idx * pitch
            px = cx - (half_w + pin_len)
            sy = cy - py
            if net == "NC":
                self.add_nc(px, sy)
            else:
                self.add_wire(px, sy, px - stub, sy)
                self.add_label(net, px - stub, sy, angle=180)

        for idx, (pnum, pname, ptype, net) in enumerate(right_pins):
            py = half_h - 2.54 - idx * pitch
            px = cx + (half_w + pin_len)
            sy = cy - py
            if net == "NC":
                self.add_nc(px, sy)
            else:
                self.add_wire(px, sy, px + stub, sy)
                self.add_label(net, px + stub, sy, angle=0)


def generate_kicad_sch() -> str:
    # Build library symbols
    lib_syms = [
        _lib_sym_2pin(
            "Device:R", "R", "R",
            '(rectangle (start -1.016 -2.54) (end 1.016 2.54) (stroke (width 0.254) (type default)) (fill (type none)))'
        ),
        _lib_sym_2pin(
            "Device:C", "C", "C",
            '(polyline (pts (xy -2.032 -0.762) (xy 2.032 -0.762)) (stroke (width 0.508) (type default)) (fill (type none)))\n'
            '        (polyline (pts (xy -2.032 0.762) (xy 2.032 0.762)) (stroke (width 0.508) (type default)) (fill (type none)))'
        ),
        _lib_sym_2pin(
            "Device:D", "D", "D",
            '(polyline (pts (xy -1.27 1.27) (xy -1.27 -1.27)) (stroke (width 0.254) (type default)) (fill (type none)))\n'
            '        (polyline (pts (xy 1.27 1.27) (xy 1.27 -1.27) (xy -1.27 0) (xy 1.27 1.27)) (stroke (width 0.254) (type default)) (fill (type none)))',
            pin1_name="K", pin2_name="A", horizontal=True
        ),
        _lib_sym_2pin(
            "Device:D_Schottky", "D", "SS34",
            '(polyline (pts (xy -1.27 1.27) (xy -1.27 -1.27)) (stroke (width 0.254) (type default)) (fill (type none)))\n'
            '        (polyline (pts (xy 1.27 1.27) (xy 1.27 -1.27) (xy -1.27 0) (xy 1.27 1.27)) (stroke (width 0.254) (type default)) (fill (type none)))',
            pin1_name="K", pin2_name="A", horizontal=True
        ),
        _lib_sym_2pin(
            "Device:LED", "D", "LED",
            '(polyline (pts (xy -1.27 1.27) (xy -1.27 -1.27)) (stroke (width 0.254) (type default)) (fill (type none)))\n'
            '        (polyline (pts (xy 1.27 1.27) (xy 1.27 -1.27) (xy -1.27 0) (xy 1.27 1.27)) (stroke (width 0.254) (type default)) (fill (type none)))',
            pin1_name="K", pin2_name="A", horizontal=True
        ),
        _lib_sym_2pin(
            "Switch:SW_Push", "SW", "SW_Push",
            '(circle (center -2.032 0) (radius 0.508) (stroke (width 0) (type default)) (fill (type none)))\n'
            '        (circle (center 2.032 0) (radius 0.508) (stroke (width 0) (type default)) (fill (type none)))\n'
            '        (polyline (pts (xy -1.524 0.508) (xy 1.524 1.524)) (stroke (width 0) (type default)) (fill (type none)))',
            horizontal=True
        ),
        _lib_sym_2pin(
            "Calculator:KEY_ENIG", "K", "KEY",
            '(circle (center -2.032 0) (radius 0.508) (stroke (width 0) (type default)) (fill (type none)))\n'
            '        (circle (center 2.032 0) (radius 0.508) (stroke (width 0) (type default)) (fill (type none)))\n'
            '        (polyline (pts (xy -1.524 1.016) (xy 1.524 1.016)) (stroke (width 0.254) (type default)) (fill (type none)))',
            horizontal=True
        ),
    ]

    # Power symbols
    for pnet, is_gnd in [("GND", True), ("+5V_VBUS", False), ("VBAT", False),
                         ("VSYS", False), ("+3V3", False), ("+2V8", False), ("+1V2", False)]:
        lib_syms.append(_lib_sym_power(f"power:{pnet}", pnet, is_gnd=is_gnd))
    lib_syms.append(_lib_sym_pwr_flag())

    # Custom IC / Connector symbols
    # 1. ESP32-S3-WROOM-1-N16R8 (Left: 1..21, Right: 22..41)
    esp_left_def = [(p, n, "passive" if n in ("GND", "3V3", "EPAD") else "bidirectional") for p, n, _ in ESP32_PINS[:21]]
    esp_right_def = [(p, n, "passive" if n in ("GND", "EPAD") else "bidirectional") for p, n, _ in ESP32_PINS[21:]]
    lib_syms.append(_lib_sym_ic("Calculator:ESP32-S3-WROOM-1", "U", "ESP32-S3-WROOM-1-N16R8", esp_left_def, esp_right_def, width=25.4))

    # 2. TYPE-C-31-M-12 (16-pin + shield)
    usbc_left = [
        ("A4/B9", "VBUS", "passive", "+5V_VBUS"),
        ("A9/B4", "VBUS2", "passive", "+5V_VBUS"),
        ("A5", "CC1", "bidirectional", "USB_CC1"),
        ("B5", "CC2", "bidirectional", "USB_CC2"),
        ("A6", "DP1", "bidirectional", "USB_D_P"),
        ("B6", "DP2", "bidirectional", "USB_D_P"),
    ]
    usbc_right = [
        ("A7", "DN1", "bidirectional", "USB_D_N"),
        ("B7", "DN2", "bidirectional", "USB_D_N"),
        ("A8", "SBU1", "bidirectional", "NC"),
        ("B8", "SBU2", "bidirectional", "NC"),
        ("A1/B12", "GND", "power_in", "GND"),
        ("A12/B1", "GND2", "power_in", "GND"),
        ("S1", "SHLD1", "passive", "GND"),
        ("S2", "SHLD2", "passive", "GND"),
        ("S3", "SHLD3", "passive", "GND"),
        ("S4", "SHLD4", "passive", "GND"),
    ]
    lib_syms.append(_lib_sym_ic("Calculator:TYPE-C-31-M-12", "J", "TYPE-C-31-M-12",
                                [(p, n, t) for p, n, t, _ in usbc_left],
                                [(p, n, t) for p, n, t, _ in usbc_right], width=20.32))

    # 3. TP4056 (SOP-8-EP)
    tp_left = [
        ("1", "TEMP", "input", "GND"),
        ("2", "PROG", "input", "TP_PROG"),
        ("3", "GND", "power_in", "GND"),
        ("4", "VCC", "power_in", "+5V_VBUS"),
        ("9", "EPAD", "power_in", "GND"),
    ]
    tp_right = [
        ("8", "CE", "input", "+5V_VBUS"),
        ("7", "CHRG", "open_collector", "LED_CHRG_N"),
        ("6", "STDBY", "open_collector", "LED_STDBY_N"),
        ("5", "BAT", "power_out", "VBAT"),
    ]
    lib_syms.append(_lib_sym_ic("Calculator:TP4056", "U", "TP4056",
                                [(p, n, t) for p, n, t, _ in tp_left],
                                [(p, n, t) for p, n, t, _ in tp_right], width=17.78))

    # 4. AO3401A P-MOSFET (3-pin)
    pmos_left = [("1", "G", "input", "+5V_VBUS"), ("2", "S", "passive", "VSYS")]
    pmos_right = [("3", "D", "passive", "VBAT")]
    lib_syms.append(_lib_sym_ic("Calculator:AO3401A", "Q", "AO3401A",
                                [(p, n, t) for p, n, t, _ in pmos_left],
                                [(p, n, t) for p, n, t, _ in pmos_right], width=12.7))

    # 5. LDO SOT-23-5 (AP2112K-3.3, ME6211-2.8, ME6211-1.2)
    ldo_left = [("1", "VIN", "power_in"), ("2", "GND", "power_in"), ("3", "EN", "input")]
    ldo_right = [("5", "VOUT", "power_out"), ("4", "NC", "no_connect")]
    lib_syms.append(_lib_sym_ic("Calculator:LDO_SOT23_5", "U", "LDO", ldo_left, ldo_right, width=15.24))

    # 6. SW_Slide (SPDT 3-pin)
    sw_left = [("1", "A", "passive"), ("2", "COM", "passive")]
    sw_right = [("3", "B", "passive")]
    lib_syms.append(_lib_sym_ic("Calculator:SW_SPDT", "SW", "SW_PWR", sw_left, sw_right, width=12.7))

    # 7. MCP23017-E/SO (28-pin)
    mcp_left = [
        ("9",  "VDD",    "power_in",  "+3V3"),
        ("10", "VSS",    "power_in",  "GND"),
        ("12", "SCL",    "input",     "I2C_SCL"),
        ("13", "SDA",    "bidirectional", "I2C_SDA"),
        ("15", "A0",     "input",     "GND"),
        ("16", "A1",     "input",     "GND"),
        ("17", "A2",     "input",     "GND"),
        ("18", "~RESET", "input",     "+3V3"),
        ("20", "INTA",   "output",    "KEY_INTA"),
        ("19", "INTB",   "output",    "NC"),
        ("11", "NC1",    "no_connect","NC"),
        ("14", "NC2",    "no_connect","NC"),
    ]
    mcp_right = [
        ("21", "GPA0", "bidirectional", "ROW0"),
        ("22", "GPA1", "bidirectional", "ROW1"),
        ("23", "GPA2", "bidirectional", "ROW2"),
        ("24", "GPA3", "bidirectional", "ROW3"),
        ("25", "GPA4", "bidirectional", "ROW4"),
        ("26", "GPA5", "bidirectional", "ROW5"),
        ("27", "GPA6", "bidirectional", "ROW6"),
        ("28", "GPA7", "bidirectional", "NC"),
        ("1",  "GPB0", "bidirectional", "COL0"),
        ("2",  "GPB1", "bidirectional", "COL1"),
        ("3",  "GPB2", "bidirectional", "COL2"),
        ("4",  "GPB3", "bidirectional", "COL3"),
        ("5",  "GPB4", "bidirectional", "COL4"),
        ("6",  "GPB5", "bidirectional", "COL5"),
        ("7",  "GPB6", "bidirectional", "COL6"),
        ("8",  "GPB7", "bidirectional", "COL7"),
    ]
    lib_syms.append(_lib_sym_ic("Calculator:MCP23017", "U", "MCP23017-E/SO",
                                [(p, n, t) for p, n, t, _ in mcp_left],
                                [(p, n, t) for p, n, t, _ in mcp_right], width=22.86))

    # 8. OV2640 24-pin FPC + 2 shield pins
    ov_left = [(p, n, "passive") for p, n, _ in OV2640_PINS[:13]]
    ov_right = [(p, n, "passive") for p, n, _ in OV2640_PINS[13:]]
    lib_syms.append(_lib_sym_ic("Calculator:OV2640_FPC_24P", "J", "OV2640-FPC-24P", ov_left, ov_right, width=22.86))

    # 9. SSD1309 7-pin OLED Header
    oled_pins = [
        ("1", "GND", "power_in", "GND"),
        ("2", "VCC", "power_in", "+3V3"),
        ("3", "SCK", "input",    "OLED_SCK"),
        ("4", "MOSI","input",    "OLED_MOSI"),
        ("5", "RES", "input",    "OLED_RES"),
        ("6", "DC",  "input",    "OLED_DC"),
        ("7", "CS",  "input",    "OLED_CS"),
    ]
    lib_syms.append(_lib_sym_ic("Calculator:SSD1309_7P", "J", "SSD1309_2.42_OLED",
                                [(p, n, t) for p, n, t, _ in oled_pins], [], width=17.78))

    # 10. 2-pin Battery Header & 3-pin UART Debug Header
    lib_syms.append(_lib_sym_ic("Calculator:Conn_2P", "J", "LiPo_2P",
                                [("1", "BAT+", "passive"), ("2", "GND", "passive")], [], width=12.7))
    lib_syms.append(_lib_sym_ic("Calculator:Conn_3P", "J", "UART_DBG",
                                [("1", "TX", "passive"), ("2", "RX", "passive"), ("3", "GND", "passive")], [], width=12.7))

    # Place components onto A2 schematic sheet (594 x 420 mm)
    sb = SchematicBuilder()

    # Section Titles
    sb.add_text("1. USB-C, TP4056 LiPo Charger, Power-Path & LDOs", 25.4, 20.32)
    sb.add_text("2. ESP32-S3-WROOM-1-N16R8 MCU, Reset/Boot & UART", 190.5, 20.32)
    sb.add_text("3. OV2640 24-Pin 0.5mm FPC Camera & SSD1309 2.42in OLED", 355.6, 20.32)
    sb.add_text("4. MCP23017 I2C Expander & 7x8 ENIG Keypad Matrix (50 Keys)", 25.4, 215.9)

    # Power Flags on nets not driven by a power_out IC pin (GND, +5V_VBUS, VSYS)
    for idx, pnet in enumerate(["GND", "+5V_VBUS", "VSYS"]):
        px = 25.4 + idx * 12.7
        py = 33.02
        sb.add_power(pnet, px, py)
        sb.add_pwr_flag(px, py + 5.08)
        sb.add_wire(px, py, px, py + 5.08)

    # --- Zone 1: USB-C & Charger ---
    sb.add_symbol("Calculator:TYPE-C-31-M-12", "J1", "TYPE-C-31-M-12", "Casio991MS:TYPE-C-31-M-12", 55.88, 66.04,
                  [p for p, _, _, _ in usbc_left + usbc_right])
    sb.wire_ic_pins(55.88, 66.04, usbc_left, usbc_right, 20.32)

    # CC1 & CC2 5.1k resistors
    for idx, (ref, net) in enumerate([("R1", "USB_CC1"), ("R2", "USB_CC2")]):
        rx, ry = 35.56 + idx * 10.16, 93.98
        sb.add_symbol("Device:R", ref, "5.1k", "Resistor_SMD:R_0603_1608Metric", rx, ry, ["1", "2"])
        sb.add_label(net, rx, ry - 3.81)
        sb.add_power("GND", rx, ry + 3.81)

    # TP4056
    sb.add_symbol("Calculator:TP4056", "U2", "TP4056", "Package_SO:SOIC-8-1EP_3.9x4.9mm_P1.27mm_EP2.41x3.3mm", 114.3, 66.04,
                  [p for p, _, _, _ in tp_left + tp_right])
    sb.wire_ic_pins(114.3, 66.04, tp_left, tp_right, 17.78)

    # R_PROG 2.4k + Charge LEDs + VBUS/VBAT caps + LiPo header
    sb.add_symbol("Device:R", "R3", "2.4k", "Resistor_SMD:R_0603_1608Metric", 96.52, 93.98, ["1", "2"])
    sb.add_label("TP_PROG", 96.52, 90.17)
    sb.add_power("GND", 96.52, 97.79)

    for idx, (rref, dref, led_net, a_net, val) in enumerate([
        ("R4", "D2", "LED_CHRG_N", "LED_CHRG_A", "RED"),
        ("R5", "D3", "LED_STDBY_N", "LED_STDBY_A", "GREEN"),
    ]):
        lx = 139.7 + idx * 12.7
        sb.add_symbol("Device:R", rref, "1k", "Resistor_SMD:R_0603_1608Metric", lx, 55.88, ["1", "2"])
        sb.add_power("+5V_VBUS", lx, 52.07)
        sb.add_wire(lx, 59.69, lx, 60.96)
        sb.add_label(a_net, lx, 60.32)
        sb.add_symbol("Device:LED", dref, val, "LED_SMD:LED_0603_1608Metric", lx, 66.04, ["1", "2"], angle=90)
        sb.add_label(led_net, lx, 71.12)

    sb.add_symbol("Calculator:Conn_2P", "J2", "LiPo_600mAh", "Connector_JST:JST_PH_B2B-PH-SM4-TB_1x02-1MP_P2.00mm_Vertical", 147.32, 93.98, ["1", "2"])
    sb.wire_ic_pins(147.32, 93.98, [("1", "BAT+", "passive", "VBAT"), ("2", "GND", "passive", "GND")], [], 12.7)

    # Power-Path: D1 (SS34) + Q1 (AO3401A) + R6 (100k) + SW_PWR
    sb.add_symbol("Device:D_Schottky", "D1", "SS34", "Diode_SMD:D_SMA", 55.88, 127.0, ["1", "2"])
    sb.add_label("VSYS", 50.8, 127.0, angle=180)
    sb.add_label("+5V_VBUS", 60.96, 127.0, angle=0)

    sb.add_symbol("Calculator:AO3401A", "Q1", "AO3401A", "Package_TO_SOT_SMD:SOT-23", 86.36, 127.0, ["1", "2", "3"])
    sb.wire_ic_pins(86.36, 127.0, pmos_left, pmos_right, 12.7)

    sb.add_symbol("Device:R", "R6", "100k", "Resistor_SMD:R_0603_1608Metric", 68.58, 139.7, ["1", "2"])
    sb.add_label("+5V_VBUS", 68.58, 135.89)
    sb.add_power("GND", 68.58, 143.51)

    sb.add_symbol("Calculator:SW_SPDT", "SW1", "SW_PWR", "Casio991MS:SW_Slide_SMD", 55.88, 160.02, ["1", "2", "3"])
    sb.wire_ic_pins(55.88, 160.02, [("1", "A", "passive", "VSYS"), ("2", "COM", "passive", "LDO_3V3_EN")],
                    [("3", "B", "passive", "GND")], 12.7)
    sb.add_symbol("Device:R", "R7", "100k", "Resistor_SMD:R_0603_1608Metric", 81.28, 160.02, ["1", "2"])
    sb.add_label("LDO_3V3_EN", 81.28, 156.21)
    sb.add_power("GND", 81.28, 163.83)

    # LDOs: U3 (AP2112K-3.3), U4 (ME6211-2.8V), U5 (ME6211-1.2V)
    ldo_configs = [
        ("U3", "AP2112K-3.3", "VSYS", "LDO_3V3_EN", "+3V3", 119.38, 132.08),
        ("U4", "ME6211C28M5G", "+3V3", "+3V3", "+2V8", 119.38, 160.02),
        ("U5", "ME6211C12M5G", "+3V3", "+3V3", "+1V2", 119.38, 187.96),
    ]
    for ref, val, vin, en_net, vout, lx, ly in ldo_configs:
        sb.add_symbol("Calculator:LDO_SOT23_5", ref, val, "Package_TO_SOT_SMD:SOT-23-5", lx, ly, ["1", "2", "3", "4", "5"])
        sb.wire_ic_pins(
            lx, ly,
            [("1", "VIN", "power_in", vin), ("2", "GND", "power_in", "GND"), ("3", "EN", "input", en_net)],
            [("5", "VOUT", "power_out", vout), ("4", "NC", "no_connect", "NC")],
            15.24
        )

    # Power Decoupling Capacitors
    caps = [
        ("C1",  "10uF",  "+5V_VBUS", 35.56, 114.3),
        ("C2",  "10uF",  "VBAT",     45.72, 114.3),
        ("C3",  "10uF",  "VSYS",     152.4, 127.0),
        ("C4",  "100nF", "VSYS",     162.56, 127.0),
        ("C5",  "10uF",  "+3V3",     152.4, 142.24),
        ("C6",  "100nF", "+3V3",     162.56, 142.24),
        ("C7",  "1uF",   "+2V8",     152.4, 160.02),
        ("C8",  "100nF", "+2V8",     162.56, 160.02),
        ("C9",  "1uF",   "+1V2",     152.4, 187.96),
        ("C10", "100nF", "+1V2",     162.56, 187.96),
    ]
    for ref, val, net, cx, cy in caps:
        sb.add_symbol("Device:C", ref, val, "Capacitor_SMD:C_0603_1608Metric", cx, cy, ["1", "2"])
        sb.add_label(net, cx, cy - 3.81)
        sb.add_power("GND", cx, cy + 3.81)

    # --- Zone 2: ESP32-S3-WROOM-1-N16R8 ---
    sb.add_symbol("Calculator:ESP32-S3-WROOM-1", "U1", "ESP32-S3-WROOM-1-N16R8", "Casio991MS:ESP32-S3-WROOM-1",
                  241.3, 81.28, [p for p, _, _ in ESP32_PINS])
    sb.wire_ic_pins(
        241.3, 81.28,
        [(p, n, "passive", net) for p, n, net in ESP32_PINS[:21]],
        [(p, n, "passive", net) for p, n, net in ESP32_PINS[21:]],
        25.4
    )

    # ESP32 EN RC + Reset Switch + Boot Switch + ESP Decoupling + Battery ADC Divider + UART Header
    sb.add_symbol("Device:R", "R8", "10k", "Resistor_SMD:R_0603_1608Metric", 198.12, 137.16, ["1", "2"])
    sb.add_power("+3V3", 198.12, 133.35)
    sb.add_label("ESP_EN", 198.12, 140.97)
    sb.add_symbol("Device:C", "C11", "1uF", "Capacitor_SMD:C_0603_1608Metric", 198.12, 149.86, ["1", "2"])
    sb.add_label("ESP_EN", 198.12, 146.05)
    sb.add_power("GND", 198.12, 153.67)

    sb.add_symbol("Switch:SW_Push", "SW2", "SW_RST", "Button_Switch_SMD:SW_SPST_PTS810", 218.44, 142.24, ["1", "2"])
    sb.add_label("ESP_EN", 213.36, 142.24, angle=180)
    sb.add_power("GND", 223.52, 142.24)

    sb.add_symbol("Device:R", "R9", "10k", "Resistor_SMD:R_0603_1608Metric", 238.76, 137.16, ["1", "2"])
    sb.add_power("+3V3", 238.76, 133.35)
    sb.add_label("ESP_BOOT", 238.76, 140.97)
    sb.add_symbol("Switch:SW_Push", "SW3", "SW_BOOT", "Button_Switch_SMD:SW_SPST_PTS810", 254.0, 142.24, ["1", "2"])
    sb.add_label("ESP_BOOT", 248.92, 142.24, angle=180)
    sb.add_power("GND", 259.08, 142.24)

    # ESP32 3V3 bulk + decoupling
    sb.add_symbol("Device:C", "C12", "10uF", "Capacitor_SMD:C_0603_1608Metric", 274.32, 142.24, ["1", "2"])
    sb.add_power("+3V3", 274.32, 138.43)
    sb.add_power("GND", 274.32, 146.05)
    sb.add_symbol("Device:C", "C13", "100nF", "Capacitor_SMD:C_0603_1608Metric", 284.48, 142.24, ["1", "2"])
    sb.add_power("+3V3", 284.48, 138.43)
    sb.add_power("GND", 284.48, 146.05)

    # Battery Voltage Divider (R10 100k, R11 100k, C14 100nF)
    sb.add_symbol("Device:R", "R10", "100k", "Resistor_SMD:R_0603_1608Metric", 203.2, 175.26, ["1", "2"])
    sb.add_label("VBAT", 203.2, 171.45)
    sb.add_label("BAT_ADC", 203.2, 179.07)
    sb.add_symbol("Device:R", "R11", "100k", "Resistor_SMD:R_0603_1608Metric", 203.2, 185.42, ["1", "2"])
    sb.add_label("BAT_ADC", 203.2, 181.61)
    sb.add_power("GND", 203.2, 189.23)
    sb.add_symbol("Device:C", "C14", "100nF", "Capacitor_SMD:C_0603_1608Metric", 215.9, 185.42, ["1", "2"])
    sb.add_label("BAT_ADC", 215.9, 181.61)
    sb.add_power("GND", 215.9, 189.23)

    # UART Debug Header
    sb.add_symbol("Calculator:Conn_3P", "J3", "UART_DBG", "Connector_PinHeader_2.54mm:PinHeader_1x03_P2.54mm_Vertical", 266.7, 177.8, ["1", "2", "3"])
    sb.wire_ic_pins(266.7, 177.8, [("1", "TX", "passive", "UART_TX"), ("2", "RX", "passive", "UART_RX"), ("3", "GND", "passive", "GND")], [], 12.7)

    # I2C 4.7k Pull-ups (MCP23017) & SCCB 4.7k Pull-ups (OV2640)
    pullups = [
        ("R12", "4.7k", "I2C_SDA",  304.8, 139.7),
        ("R13", "4.7k", "I2C_SCL",  314.96, 139.7),
        ("R14", "4.7k", "CAM_SIOD", 325.12, 139.7),
        ("R15", "4.7k", "CAM_SIOC", 335.28, 139.7),
    ]
    for ref, val, net, rx, ry in pullups:
        sb.add_symbol("Device:R", ref, val, "Resistor_SMD:R_0603_1608Metric", rx, ry, ["1", "2"])
        sb.add_power("+3V3", rx, ry - 3.81)
        sb.add_label(net, rx, ry + 3.81)

    # --- Zone 3: OV2640 FPC & SSD1309 OLED ---
    sb.add_symbol("Calculator:OV2640_FPC_24P", "J4", "OV2640-FPC-24P", "Casio991MS:FPC_0.5mm_24P_Bottom",
                  396.24, 68.58, [p for p, _, _ in OV2640_PINS])
    sb.wire_ic_pins(
        396.24, 68.58,
        [(p, n, "passive", net) for p, n, net in OV2640_PINS[:13]],
        [(p, n, "passive", net) for p, n, net in OV2640_PINS[13:]],
        22.86
    )

    # OV2640 Hardware RC Reset + PWDN pull-down + local decoupling
    sb.add_symbol("Device:R", "R16", "10k", "Resistor_SMD:R_0603_1608Metric", 365.76, 114.3, ["1", "2"])
    sb.add_power("+3V3", 365.76, 110.49)
    sb.add_label("CAM_RESET", 365.76, 118.11)
    sb.add_symbol("Device:C", "C15", "100nF", "Capacitor_SMD:C_0603_1608Metric", 365.76, 127.0, ["1", "2"])
    sb.add_label("CAM_RESET", 365.76, 123.19)
    sb.add_power("GND", 365.76, 130.81)

    sb.add_symbol("Device:R", "R17", "10k", "Resistor_SMD:R_0603_1608Metric", 381.0, 127.0, ["1", "2"])
    sb.add_label("CAM_PWDN", 381.0, 123.19)
    sb.add_power("GND", 381.0, 130.81)

    for ref, val, net, cx in [("C16", "100nF", "+2V8", 396.24), ("C17", "100nF", "+1V2", 406.4), ("C18", "100nF", "+3V3", 416.56)]:
        sb.add_symbol("Device:C", ref, val, "Capacitor_SMD:C_0603_1608Metric", cx, 127.0, ["1", "2"])
        sb.add_label(net, cx, 123.19)
        sb.add_power("GND", cx, 130.81)

    # SSD1309 7-pin OLED Header
    sb.add_symbol("Calculator:SSD1309_7P", "J5", "SSD1309_2.42_OLED", "Connector_PinHeader_2.54mm:PinHeader_1x07_P2.54mm_Vertical",
                  396.24, 162.56, [p for p, _, _, _ in oled_pins])
    sb.wire_ic_pins(396.24, 162.56, oled_pins, [], 17.78)

    # --- Zone 4: MCP23017 + 50-Key ENIG Keypad Matrix ---
    sb.add_symbol("Calculator:MCP23017", "U6", "MCP23017-E/SO", "Package_SO:SOIC-28W_7.5x17.9mm_P1.27mm",
                  68.58, 266.7, [p for p, _, _, _ in mcp_left + mcp_right])
    sb.wire_ic_pins(68.58, 266.7, mcp_left, mcp_right, 22.86)

    sb.add_symbol("Device:C", "C19", "100nF", "Capacitor_SMD:C_0603_1608Metric", 45.72, 317.5, ["1", "2"])
    sb.add_power("+3V3", 45.72, 313.69)
    sb.add_power("GND", 45.72, 321.31)

    # Place 50 Keys + 50 1N4148WS Anti-Ghosting Diodes in a clean 10-column x 5-row schematic grid
    for idx, (kref, klabel, _, _, row, col) in enumerate(KEYPAD_KEYS):
        gx = 132.08 + (idx % 10) * 38.1
        gy = 236.22 + (idx // 10) * 27.94
        dref = f"D_K{idx + 1}"
        mid_net = f"K_{kref}_D"

        sb.add_symbol("Calculator:KEY_ENIG", kref, f"{klabel}", "Casio991MS:Keypad_ENIG_Comb_5x4mm", gx, gy, ["1", "2"])
        sb.add_wire(gx - 5.08, gy, gx - 7.62, gy)
        sb.add_label(f"ROW{row}", gx - 7.62, gy, angle=180)
        sb.add_wire(gx + 5.08, gy, gx + 10.16, gy)
        sb.add_label(mid_net, gx + 7.62, gy)

        sb.add_symbol("Device:D", dref, "1N4148WS", "Diode_SMD:D_SOD-323", gx + 15.24, gy, ["1", "2"])
        sb.add_wire(gx + 20.32, gy, gx + 22.86, gy)
        sb.add_label(f"COL{col}", gx + 22.86, gy, angle=0)

    return (
        f'(kicad_sch (version 20231120) (generator "eeschema") (generator_version "8.0")\n'
        f'  (uuid "{ROOT_SCH_UUID}")\n'
        f'  (paper "A2")\n'
        f'  (title_block\n'
        f'    (title "Casio fx-991MS / JS-82MS ESP32-S3 Smart Calculator")\n'
        f'    (date "2026-11-29")\n'
        f'    (rev "1.0")\n'
        f'  )\n'
        f'  (lib_symbols\n'
        + "\n".join(lib_syms) + "\n"
        f'  )\n'
        + "\n".join(sb.items) + "\n"
        f'  (sheet_instances\n'
        f'    (path "/" (page "1"))\n'
        f'  )\n'
        f')\n'
    )


# ---------------------------------------------------------------------------
# 4. KiCad PCB Generator (.kicad_pcb)
# ---------------------------------------------------------------------------

class PCBBuilder:
    def __init__(self):
        self.nets = {"": 0}
        self.footprints = []
        self.graphics = []
        self.zones = []
        self.global_pads = []

    def net_id(self, name: str) -> int:
        if not name or name == "NC":
            return 0
        if name not in self.nets:
            self.nets[name] = len(self.nets)
        return self.nets[name]

    def add_edge_line(self, x1, y1, x2, y2):
        self.graphics.append(
            f'  (gr_line (start {x1:.3f} {y1:.3f}) (end {x2:.3f} {y2:.3f}) '
            f'(stroke (width 0.15) (type default)) (layer "Edge.Cuts") (uuid "{uid(f"ec_{len(self.graphics)}")}"))'
        )

    def add_graphic_rect(self, x1, y1, x2, y2, layer="F.SilkS", width=0.12):
        self.graphics.append(
            f'  (gr_rect (start {x1:.3f} {y1:.3f}) (end {x2:.3f} {y2:.3f}) '
            f'(stroke (width {width}) (type default)) (fill none) (layer "{layer}") (uuid "{uid(f"gr_{len(self.graphics)}")}"))'
        )

    def add_graphic_text(self, text, x, y, layer="F.SilkS", size=1.0, mirror=False):
        just = " (justify mirror)" if mirror else ""
        self.graphics.append(
            f'  (gr_text "{text}" (at {x:.3f} {y:.3f} 0) (layer "{layer}") (uuid "{uid(f"gt_{len(self.graphics)}")}")\n'
            f'    (effects (font (size {size} {size}) (thickness 0.15)){just})\n'
            f'  )'
        )

    def add_keepout_zone(self, pts: list, name: str = "ANTENNA_KEEPOUT"):
        pts_str = " ".join(f"(xy {x:.3f} {y:.3f})" for x, y in pts)
        self.zones.append(
            f'  (zone (net 0) (net_name "") (layers "F.Cu" "B.Cu") (uuid "{uid(f"kz_{name}")}")\n'
            f'    (name "{name}")\n'
            f'    (hatch edge 0.5)\n'
            f'    (connect_pads (clearance 0))\n'
            f'    (min_thickness 0.25)\n'
            f'    (keepout (tracks not_allowed) (vias not_allowed) (pads not_allowed) (copperpour not_allowed) (footprints not_allowed))\n'
            f'    (fill (thermal_gap 0.5) (thermal_bridge_width 0.5))\n'
            f'    (polygon (pts {pts_str}))\n'
            f'  )'
        )

    def add_copper_zone(self, net_name: str, layer: str, pts: list):
        nid = self.net_id(net_name)
        pts_str = " ".join(f"(xy {x:.3f} {y:.3f})" for x, y in pts)
        self.zones.append(
            f'  (zone (net {nid}) (net_name "{net_name}") (layer "{layer}") (uuid "{uid(f"cz_{layer}_{net_name}")}")\n'
            f'    (hatch edge 0.5)\n'
            f'    (connect_pads yes (clearance 0.18))\n'
            f'    (min_thickness 0.15)\n'
            f'    (fill (thermal_gap 0.20) (thermal_bridge_width 0.20))\n'
            f'    (polygon (pts {pts_str}))\n'
            f'  )'
        )

    MODEL_MAP = {
        "Resistor_SMD:R_0603_1608Metric": ("${KICAD10_3DMODEL_DIR}/Resistor_SMD.3dshapes/R_0603_1608Metric.step", (0, 0, 0), (0, 0, 0)),
        "Capacitor_SMD:C_0603_1608Metric": ("${KICAD10_3DMODEL_DIR}/Capacitor_SMD.3dshapes/C_0603_1608Metric.step", (0, 0, 0), (0, 0, 0)),
        "LED_SMD:LED_0603_1608Metric": ("${KICAD10_3DMODEL_DIR}/LED_SMD.3dshapes/LED_0603_1608Metric.step", (0, 0, 0), (0, 0, 0)),
        "Diode_SMD:D_SOD-323": ("${KICAD10_3DMODEL_DIR}/Diode_SMD.3dshapes/D_SOD-323.step", (0, 0, 0), (0, 0, 0)),
        "Diode_SMD:D_SMA": ("${KICAD10_3DMODEL_DIR}/Diode_SMD.3dshapes/D_SMA.step", (0, 0, 0), (0, 0, 0)),
        "Package_TO_SOT_SMD:SOT-23": ("${KICAD10_3DMODEL_DIR}/Package_TO_SOT_SMD.3dshapes/SOT-23.step", (0, 0, 0), (0, 0, 90)),
        "Package_TO_SOT_SMD:SOT-23-5": ("${KICAD10_3DMODEL_DIR}/Package_TO_SOT_SMD.3dshapes/SOT-23-5.step", (0, 0, 0), (0, 0, 0)),
        "Package_SO:SOIC-8-1EP_3.9x4.9mm_P1.27mm_EP2.41x3.3mm": ("${KICAD10_3DMODEL_DIR}/Package_SO.3dshapes/SOIC-8-1EP_3.9x4.9mm_P1.27mm_EP2.41x3.81mm.step", (0, 0, 0), (0, 0, 0)),
        "Package_SO:SOIC-28W_7.5x17.9mm_P1.27mm": ("${KICAD10_3DMODEL_DIR}/Package_SO.3dshapes/SOIC-28W_7.5x17.9mm_P1.27mm.step", (0, 0, 0), (0, 0, 0)),
        "Button_Switch_SMD:SW_SPST_PTS810": ("${KICAD10_3DMODEL_DIR}/Button_Switch_SMD.3dshapes/SW_SPST_PTS810.step", (0, 0, 0), (0, 0, 0)),
        "Casio991MS:SW_Slide_SMD": ("${KICAD10_3DMODEL_DIR}/Button_Switch_SMD.3dshapes/SW_SPDT_PCM12.step", (0, 0, 0), (0, 0, 0)),
        "Casio991MS:ESP32-S3-WROOM-1": ("${KICAD10_3DMODEL_DIR}/RF_Module.3dshapes/ESP32-S3-WROOM-1.step", (0, 2.36, 0), (0, 0, 0)),
        "Casio991MS:FPC_0.5mm_24P_Bottom": [
            ("${KICAD10_3DMODEL_DIR}/Connector_FFC-FPC.3dshapes/Hirose_FH12-24S-0.5SH_1x24-1MP_P0.50mm_Horizontal.step", (0, 0, 0), (0, 0, 0)),
            ("${KIPRJMOD}/3dmodels/OV2640_FPC_24P_Module.wrl", (0, 0, 0), (0, 0, 0)),
        ],
        "Casio991MS:TYPE-C-31-M-12": ("${KICAD10_3DMODEL_DIR}/Connector_USB.3dshapes/USB_C_Receptacle_GCT_USB4105-xx-A_16P_TopMnt_Horizontal.step", (0, 1.38, 0), (0, 0, 180)),
        "Connector_JST:JST_PH_B2B-PH-SM4-TB_1x02-1MP_P2.00mm_Vertical": [
            ("${KICAD10_3DMODEL_DIR}/Connector_JST.3dshapes/JST_PH_B2B-PH-K_1x02_P2.00mm_Vertical.step", (-1.0, 0, 0), (0, 0, 0)),
            ("${KIPRJMOD}/3dmodels/LiPo_452540_600mAh.wrl", (0, 0, 0), (0, 0, 0)),
        ],
        "Connector_PinHeader_2.54mm:PinHeader_1x07_P2.54mm_Vertical": [
            ("${KICAD10_3DMODEL_DIR}/Connector_PinHeader_2.54mm.3dshapes/PinHeader_1x07_P2.54mm_Vertical.step", (-7.62, 0, 0), (0, 0, -90)),
            ("${KIPRJMOD}/3dmodels/OLED_242_SSD1309_7P.wrl", (0, 0, 0), (0, 0, 0)),
        ],
        "Connector_PinHeader_2.54mm:PinHeader_1x03_P2.54mm_Vertical": ("${KICAD10_3DMODEL_DIR}/Connector_PinHeader_2.54mm.3dshapes/PinHeader_1x03_P2.54mm_Vertical.step", (-2.54, 0, 0), (0, 0, -90)),
    }


    def add_footprint(self, lib_id: str, ref: str, val: str, x: float, y: float,
                      angle: float, layer: str, attr: str, pads: list,
                      lines: list = None, silk_label: str = None):
        """
        Constructs a footprint canonically on F.Cu and automatically applies KiCad's
        FOOTPRINT::Flip() X-axis mirror (local y -> -y) when layer == 'B.Cu'.
        """
        lines = lines or []
        is_back = (layer == "B.Cu")
        silk_layer = "B.SilkS" if is_back else "F.SilkS"
        fab_layer = "B.Fab" if is_back else "F.Fab"
        just_mirror = " (justify mirror)" if is_back else ""

        def map_y(val_y: float) -> float:
            return -val_y if is_back else val_y

        def map_layer(l: str) -> str:
            if not is_back:
                return l
            if l.startswith("F."):
                return "B." + l[2:]
            return l

        pad_strs = []
        rad = math.radians(-angle)
        cos_a, sin_a = math.cos(rad), math.sin(rad)
        rot90 = abs(angle % 180 - 90) < 1
        pad_ang_str = f" {angle:.1f}" if angle != 0 else ""
        for p in pads:
            pnum, ptype, pshape, px, py, sx, sy, p_layers, net_name, drill = p
            nid = self.net_id(net_name)
            m_py = map_y(py)
            mapped_layers = [map_layer(l) for l in p_layers]
            m_layers = " ".join(f'"{l}"' for l in mapped_layers)
            drill_str = f' (drill {drill:.3f})' if drill else ""
            net_str = f' (net {nid} "{net_name}")' if nid > 0 else ""
            pad_strs.append(
                f'    (pad "{pnum}" {ptype} {pshape} (at {px:.3f} {m_py:.3f}{pad_ang_str}) (size {sx:.3f} {sy:.3f}){drill_str} '
                f'(layers {m_layers}){net_str} (uuid "{uid(f"pad_{ref}_{pnum}_{px}_{py}")}"))'
            )
            if ptype != "np_thru_hole":
                gx = x + px * cos_a - m_py * sin_a
                gy = y + px * sin_a + m_py * cos_a
                gw, gh = (sy, sx) if rot90 else (sx, sy)
                self.global_pads.append({
                    "ref": ref, "pnum": pnum, "net": net_name, "nid": nid,
                    "x": gx, "y": gy, "w": gw, "h": gh,
                    "layers": mapped_layers, "is_th": (ptype == "thru_hole")
                })

        line_strs = []
        for lx1, ly1, lx2, ly2, llayer, lw in lines:
            line_strs.append(
                f'    (fp_line (start {lx1:.3f} {map_y(ly1):.3f}) (end {lx2:.3f} {map_y(ly2):.3f}) '
                f'(stroke (width {lw}) (type default)) (layer "{map_layer(llayer)}") (uuid "{uid(f"fpl_{ref}_{len(line_strs)}")}"))'
            )

        if silk_label:
            line_strs.append(
                f'    (fp_text user "{silk_label}" (at 0 {map_y(-2.8):.3f} 0) (layer "{silk_layer}") (uuid "{uid(f"fpt_{ref}")}")\n'
                f'      (effects (font (size 0.8 0.8) (thickness 0.12)){just_mirror})\n'
                f'    )'
            )

        model_str = ""
        if lib_id in self.MODEL_MAP:
            entry = self.MODEL_MAP[lib_id]
            models = entry if isinstance(entry, list) else [entry]
            for mpath, (ox, oy, oz), (rx, ry, rz) in models:
                model_str += (
                    f'    (model "{mpath}"\n'
                    f'      (offset (xyz {ox} {oy} {oz}))\n'
                    f'      (scale (xyz 1 1 1))\n'
                    f'      (rotate (xyz {rx} {ry} {rz}))\n'
                    f'    )\n'
                )

        self.footprints.append(
            f'  (footprint "{lib_id}" (layer "{layer}") (uuid "{uid(f"fp_{ref}")}")\n'
            f'    (at {x:.3f} {y:.3f} {angle:.1f})\n'
            f'    (property "Reference" "{ref}" (at 0 {map_y(-1.8):.3f} 0) (layer "{silk_layer}") (uuid "{uid(f"fpr_{ref}")}")\n'
            f'      (effects (font (size 0.8 0.8) (thickness 0.12)){just_mirror})\n'
            f'    )\n'
            f'    (property "Value" "{val}" (at 0 {map_y(1.8):.3f} 0) (layer "{fab_layer}") (uuid "{uid(f"fpv_{ref}")}")\n'
            f'      (effects (font (size 0.8 0.8) (thickness 0.12)){just_mirror})\n'
            f'    )\n'
            f'    (attr {attr})\n'
            + ("\n".join(line_strs) + "\n" if line_strs else "")
            + "\n".join(pad_strs) + "\n"
            + model_str
            + f'  )'
        )


# Footprint Helpers
def pads_0603(n1: str, n2: str):
    return [
        ("1", "smd", "rect", -0.8, 0.0, 0.9, 0.95, ["F.Cu", "F.Paste", "F.Mask"], n1, None),
        ("2", "smd", "rect",  0.8, 0.0, 0.9, 0.95, ["F.Cu", "F.Paste", "F.Mask"], n2, None),
    ]


def lines_box(w: float, h: float, layer="F.SilkS"):
    hw, hh = w / 2.0, h / 2.0
    return [
        (-hw, -hh, hw, -hh, layer, 0.12),
        (hw, -hh, hw, hh, layer, 0.12),
        (hw, hh, -hw, hh, layer, 0.12),
        (-hw, hh, -hw, -hh, layer, 0.12),
    ]


def pads_sod323(k_net: str, a_net: str):
    return [
        ("1", "smd", "rect", -1.1, 0.0, 0.8, 0.8, ["F.Cu", "F.Paste", "F.Mask"], k_net, None),
        ("2", "smd", "rect",  1.1, 0.0, 0.8, 0.8, ["F.Cu", "F.Paste", "F.Mask"], a_net, None),
    ]


def pads_sot23_5(nets: list):
    # Pin 1,2,3 on left (-1.3, y=-0.95, 0, +0.95); Pin 4,5 on right (+1.3, y=+0.95, -0.95)
    coords = [(-1.3, -0.95), (-1.3, 0.0), (-1.3, 0.95), (1.3, 0.95), (1.3, -0.95)]
    return [
        (str(i + 1), "smd", "rect", cx, cy, 1.0, 0.55, ["F.Cu", "F.Paste", "F.Mask"], nets[i], None)
        for i, (cx, cy) in enumerate(coords)
    ]


def pads_enig_comb(row_net: str, col_net: str):
    """
    Custom ENIG interdigitated carbon-pill comb pad (5.0 x 4.0 mm) on F.Cu.
    No solder paste! Exposed F.Mask over entire comb for gold-plated ENIG contact.
    """
    pads = []
    # Left bus bar + 3 horizontal fingers (Pad 1 = row_net)
    pads.append(("1", "smd", "rect", -2.2, 0.0, 0.5, 3.6, ["F.Cu", "F.Mask"], row_net, None))
    for fy in [-1.2, 0.0, 1.2]:
        pads.append(("1", "smd", "rect", -0.2, fy, 3.5, 0.32, ["F.Cu", "F.Mask"], row_net, None))
    # Right bus bar + 3 interleaved fingers (Pad 2 = col_net)
    pads.append(("2", "smd", "rect", 2.2, 0.0, 0.5, 3.6, ["F.Cu", "F.Mask"], col_net, None))
    for fy in [-0.6, 0.6]:
        pads.append(("2", "smd", "rect", 0.2, fy, 3.5, 0.32, ["F.Cu", "F.Mask"], col_net, None))
    return pads


def generate_kicad_pcb(bom_rows: list, cpl_rows: list) -> str:
    pcb = PCBBuilder()

    # Board outline: Casio fx-991MS / JS-82MS 140 x 68 mm tapered profile
    outline = [
        (4.0,   0.0),
        (64.0,  0.0),
        (64.0,  32.0),
        (68.0,  40.0),
        (68.0,  137.0),
        (65.0,  140.0),
        (3.0,   140.0),
        (0.0,   137.0),
        (0.0,   40.0),
        (4.0,   32.0),
    ]
    for i in range(len(outline)):
        x1, y1 = outline[i]
        x2, y2 = outline[(i + 1) % len(outline)]
        pcb.add_edge_line(x1, y1, x2, y2)

    # Display active-area alignment guide on F.Fab / F.SilkS (55.01 x 27.49 mm)
    pcb.add_graphic_rect(6.5, 8.0, 61.5, 35.5, layer="F.Fab", width=0.15)
    pcb.add_graphic_text("2.42in SSD1309 OLED ACTIVE AREA (55x27.5mm)", 34.0, 21.5, layer="F.Fab", size=1.0)

    # 4 Mounting Holes (M2.0 / 2.2mm drill)
    for idx, (hx, hy) in enumerate([(5.0, 42.5), (63.0, 42.5), (5.0, 134.5), (63.0, 134.5)], 1):
        pcb.add_footprint(
            "MountingHole:MountingHole_2.2mm_M2", f"H{idx}", "M2_Hole",
            hx, hy, 0, "F.Cu", "exclude_from_pos_files exclude_from_bom",
            [("", "np_thru_hole", "circle", 0, 0, 2.2, 2.2, ["*.Cu", "*.Mask"], "", 2.2)],
            lines=[]
        )

    # 7-pin OLED Header on F.Cu (above display active area)
    oled_nets = ["GND", "+3V3", "OLED_SCK", "OLED_MOSI", "OLED_RES", "OLED_DC", "OLED_CS"]
    oled_pads = [
        (str(i + 1), "thru_hole", "rect" if i == 0 else "circle", (i - 3) * 2.54, 0, 1.7, 1.7,
         ["*.Cu", "*.Mask"], oled_nets[i], 1.0)
        for i in range(7)
    ]
    pcb.add_footprint("Connector_PinHeader_2.54mm:PinHeader_1x07_P2.54mm_Vertical",
                      "J5", "SSD1309_7P", 28.0, 4.0, 0, "F.Cu", "through_hole",
                      oled_pads, lines=lines_box(18.5, 2.6))

    # 50 ENIG Keypad Comb Pads on F.Cu + 50 1N4148WS Diodes on B.Cu directly behind
    for idx, (kref, klabel, kx, ky, row, col) in enumerate(KEYPAD_KEYS):
        mid_net = f"K_{kref}_D"
        pcb.add_footprint(
            "Casio991MS:Keypad_ENIG_Comb_5x4mm", kref, klabel,
            kx, ky, 0, "F.Cu", "smd exclude_from_pos_files exclude_from_bom",
            pads_enig_comb(f"ROW{row}", mid_net),
            lines=lines_box(5.4, 4.4, "F.CrtYd"),
            silk_label=klabel
        )
        dref = f"D_K{idx + 1}"
        # Keep y=87.5..97.5 clear for MCP23017 and y=128..140 clear for power/USB-C
        if 85.0 <= ky <= 90.0:
            dy = ky - 4.0
        elif 96.0 <= ky <= 100.0:
            dy = ky + 4.5
        elif ky >= 124.0:
            dy = ky - 2.8
        else:
            dy = ky + 2.8
        pcb.add_footprint(
            "Diode_SMD:D_SOD-323", dref, "1N4148WS",
            kx, dy, 0, "B.Cu", "smd",
            pads_sod323(mid_net, f"COL{col}"),
            lines=lines_box(2.8, 1.4, "B.SilkS")
        )
        bom_rows.append((dref, "1N4148WS", "SOD-323", "C2128", "Anti-ghosting matrix diode"))
        cpl_rows.append((dref, kx, dy, 0, "bottom"))

    # --- Bottom Layer (B.Cu) Main Subsystems ---
    # 1. ESP32-S3-WROOM-1-N16R8 at upper-right (antenna pointing UP to y=0..6mm edge)
    esp_x, esp_y = 51.0, 20.0
    esp_pads = []
    # Pins 1..14 along left edge (x = -8.75, y = -7.62 + i*1.27)
    for i in range(14):
        pnum, _, net = ESP32_PINS[i]
        esp_pads.append((pnum, "smd", "rect", -8.75, -7.62 + i * 1.27, 1.5, 0.85, ["F.Cu", "F.Paste", "F.Mask"], net, None))
    # Pins 15..26 along bottom edge (y = +10.25, x = -7.00 + i*1.27)
    for i in range(12):
        pnum, _, net = ESP32_PINS[14 + i]
        esp_pads.append((pnum, "smd", "rect", -6.985 + i * 1.27, 10.16, 0.85, 1.5, ["F.Cu", "F.Paste", "F.Mask"], net, None))
    # Pins 27..40 along right edge going up (x = +8.75, y = +8.89 - i*1.27)
    for i in range(14):
        pnum, _, net = ESP32_PINS[26 + i]
        esp_pads.append((pnum, "smd", "rect", 8.75, 8.89 - i * 1.27, 1.5, 0.85, ["F.Cu", "F.Paste", "F.Mask"], net, None))
    # Pin 41 EPAD
    esp_pads.append(("41", "smd", "rect", 0.0, 0.5, 4.0, 4.0, ["F.Cu", "F.Paste", "F.Mask"], "GND", None))

    pcb.add_footprint(
        "Casio991MS:ESP32-S3-WROOM-1", "U1", "ESP32-S3-WROOM-1-N16R8",
        48.0, 20.5, 180, "B.Cu", "smd", esp_pads,
        lines=lines_box(18.0, 25.5, "B.SilkS")
    )
    bom_rows.append(("U1", "ESP32-S3-WROOM-1-N16R8", "SMD-Module", "C2913202", "Main MCU 16MB Flash 8MB Octal PSRAM"))
    cpl_rows.append(("U1", 48.0, 20.5, 180, "bottom"))

    # Antenna Keep-Out Zone (top-right above ESP32 pins 1 & 40 at y=12.88: y = 0.2..11.5, x = 38.0..60.8)
    pcb.add_keepout_zone([(38.0, 0.2), (60.8, 0.2), (60.8, 11.5), (38.0, 11.5)], "ESP32_ANTENNA_KEEPOUT")

    # 2. OV2640 24-Pin 0.5mm Bottom-Contact FPC Connector on B.Cu (center-left upper area)
    ov_x, ov_y = 24.0, 20.0
    ov_pads = []
    for i in range(24):
        pnum, _, net = OV2640_PINS[i]
        px = (i - 11.5) * 0.5
        ov_pads.append((pnum, "smd", "rect", px, -1.8, 0.30, 1.3, ["F.Cu", "F.Paste", "F.Mask"], net, None))
    ov_pads.append(("25", "smd", "rect", -7.0, 0.5, 1.4, 2.0, ["F.Cu", "F.Paste", "F.Mask"], "GND", None))
    ov_pads.append(("26", "smd", "rect",  7.0, 0.5, 1.4, 2.0, ["F.Cu", "F.Paste", "F.Mask"], "GND", None))
    pcb.add_footprint(
        "Casio991MS:FPC_0.5mm_24P_Bottom", "J4", "OV2640-FPC-24P",
        ov_x, ov_y, 0, "B.Cu", "smd", ov_pads,
        lines=lines_box(15.5, 5.2, "B.SilkS")
    )
    bom_rows.append(("J4", "AFC01-S24FCA-00", "FPC-0.5mm-24P-Bottom", "C262669", "24-pin 0.5mm bottom-contact FPC for OV2640"))
    cpl_rows.append(("J4", ov_x, ov_y, 0, "bottom"))

    # 3. MCP23017-E/SO (SOIC-28) on B.Cu in clear gap between Row 4 (87mm) and Row 5 (98mm)
    mcp_x, mcp_y = 34.0, 92.5
    mcp_left_nets = [
        "COL0", "COL1", "COL2", "COL3", "COL4", "COL5", "COL6", "COL7",
        "+3V3", "GND", "NC", "I2C_SCL", "I2C_SDA", "NC"
    ]
    mcp_right_nets = [
        "GND", "GND", "GND", "+3V3", "NC", "KEY_INTA",
        "ROW0", "ROW1", "ROW2", "ROW3", "ROW4", "ROW5", "ROW6", "NC"
    ]
    mcp_pads = []
    for i in range(14):
        py = -8.255 + i * 1.27
        mcp_pads.append((str(i + 1), "smd", "rect", -4.7, py, 1.9, 0.65, ["F.Cu", "F.Paste", "F.Mask"], mcp_left_nets[i], None))
    for i in range(14):
        py = 8.255 - i * 1.27
        mcp_pads.append((str(15 + i), "smd", "rect", 4.7, py, 1.9, 0.65, ["F.Cu", "F.Paste", "F.Mask"], mcp_right_nets[i], None))
    pcb.add_footprint(
        "Package_SO:SOIC-28W_7.5x17.9mm_P1.27mm", "U6", "MCP23017-E/SO",
        mcp_x, mcp_y, 90, "B.Cu", "smd", mcp_pads,
        lines=lines_box(7.5, 17.9, "B.SilkS")
    )
    bom_rows.append(("U6", "MCP23017-E/SO", "SOIC-28", "C47023", "16-bit I2C keypad matrix expander"))
    cpl_rows.append(("U6", mcp_x, mcp_y, 90, "bottom"))

    # 4. USB-C TYPE-C-31-M-12 (official single-row 12-pad layout) at bottom edge (x = 16.5, y = 136.5)
    # Pad row sits on board interior side (y = 134.2), plug mouth faces bottom edge (y = 140.0)
    usb_x, usb_y = 16.5, 136.5
    usb_row = [
        ("A1/B12", "GND",      -3.20, 0.60),
        ("A4/B9",  "+5V_VBUS", -2.40, 0.60),
        ("B8",     "NC",       -1.75, 0.30),
        ("A5",     "USB_CC1",  -1.25, 0.30),
        ("B7",     "USB_D_N",  -0.75, 0.30),
        ("A6",     "USB_D_P",  -0.25, 0.30),
        ("A7",     "USB_D_N",   0.25, 0.30),
        ("B6",     "USB_D_P",   0.75, 0.30),
        ("A8",     "NC",        1.25, 0.30),
        ("B5",     "USB_CC2",   1.75, 0.30),
        ("A9/B4",  "+5V_VBUS",  2.40, 0.60),
        ("A12/B1", "GND",       3.20, 0.60),
    ]
    usb_pads = [
        (pnum, "smd", "rect", px, 2.3, pw, 1.15, ["F.Cu", "F.Paste", "F.Mask"], net, None)
        for pnum, net, px, pw in usb_row
    ]
    for idx, (sx, sy) in enumerate([(-4.32, 1.8), (4.32, 1.8), (-4.32, -1.5), (4.32, -1.5)], 1):
        usb_pads.append((f"S{idx}", "thru_hole", "oval", sx, sy, 1.2, 1.8, ["*.Cu", "*.Mask"], "GND", 0.7))

    pcb.add_footprint(
        "Casio991MS:TYPE-C-31-M-12", "J1", "TYPE-C-31-M-12",
        usb_x, usb_y, 0, "B.Cu", "smd", usb_pads,
        lines=lines_box(8.94, 7.3, "B.SilkS")
    )
    bom_rows.append(("J1", "TYPE-C-31-M-12", "USB-C-16P", "C165948", "16-pin USB-C receptacle"))
    cpl_rows.append(("J1", usb_x, usb_y, 0, "bottom"))

    # 5. Power Subsystem on B.Cu (lower region y = 129..138 mm, x = 24..61 mm)
    # TP4056 (SOP-8-EP)
    tp_x, tp_y = 30.5, 134.5
    tp_nets = ["GND", "TP_PROG", "GND", "+5V_VBUS", "VBAT", "LED_STDBY_N", "LED_CHRG_N", "+5V_VBUS"]
    tp_pads = []
    for i in range(4):
        tp_pads.append((str(i + 1), "smd", "rect", -2.7, -1.905 + i * 1.27, 1.55, 0.6, ["F.Cu", "F.Paste", "F.Mask"], tp_nets[i], None))
    for i in range(4):
        tp_pads.append((str(5 + i), "smd", "rect", 2.7, 1.905 - i * 1.27, 1.55, 0.6, ["F.Cu", "F.Paste", "F.Mask"], tp_nets[4 + i], None))
    tp_pads.append(("9", "smd", "rect", 0.0, 0.0, 2.4, 3.3, ["F.Cu", "F.Paste", "F.Mask"], "GND", None))
    pcb.add_footprint("Package_SO:SOIC-8-1EP_3.9x4.9mm_P1.27mm_EP2.41x3.3mm", "U2", "TP4056",
                      tp_x, tp_y, 0, "B.Cu", "smd", tp_pads, lines=lines_box(3.9, 4.9, "B.SilkS"))
    bom_rows.append(("U2", "TP4056", "SOP-8-EP", "C16581", "LiPo charger 500mA"))
    cpl_rows.append(("U2", tp_x, tp_y, 0, "bottom"))

    # SS34 Diode (D1) & AO3401A MOSFET (Q1)
    pcb.add_footprint("Diode_SMD:D_SMA", "D1", "SS34", 42.0, 134.5, 0, "B.Cu", "smd",
                      [("1", "smd", "rect", -2.0, 0, 1.5, 1.7, ["F.Cu", "F.Paste", "F.Mask"], "VSYS", None),
                       ("2", "smd", "rect",  2.0, 0, 1.5, 1.7, ["F.Cu", "F.Paste", "F.Mask"], "+5V_VBUS", None)],
                      lines=lines_box(4.5, 2.7, "B.SilkS"))
    bom_rows.append(("D1", "SS34", "SMA", "C8678", "Power-path Schottky diode"))
    cpl_rows.append(("D1", 42.0, 134.5, 0, "bottom"))

    pcb.add_footprint("Package_TO_SOT_SMD:SOT-23", "Q1", "AO3401A", 47.2, 134.5, 0, "B.Cu", "smd",
                      [("1", "smd", "rect", -0.95, 1.1, 0.6, 0.7, ["F.Cu", "F.Paste", "F.Mask"], "+5V_VBUS", None),
                       ("2", "smd", "rect",  0.95, 1.1, 0.6, 0.7, ["F.Cu", "F.Paste", "F.Mask"], "VSYS", None),
                       ("3", "smd", "rect",  0.0, -1.1, 0.6, 0.7, ["F.Cu", "F.Paste", "F.Mask"], "VBAT", None)],
                      lines=lines_box(2.9, 1.3, "B.SilkS"))
    bom_rows.append(("Q1", "AO3401A", "SOT-23", "C15127", "P-MOSFET ideal-diode battery power-path"))
    cpl_rows.append(("Q1", 47.2, 134.5, 0, "bottom"))

    # 3 LDOs (U3: 3.3V, U4: 2.8V, U5: 1.2V)
    ldo_placements = [
        ("U3", "AP2112K-3.3", ["VSYS", "GND", "LDO_3V3_EN", "NC", "+3V3"], 52.8, 134.5, "C51118", "3.3V 600mA main LDO"),
        ("U4", "ME6211C28M5G", ["+3V3", "GND", "+3V3", "NC", "+2V8"], 13.0, 32.0, "C53099", "2.8V OV2640 AVDD LDO"),
        ("U5", "ME6211C12M5G", ["+3V3", "GND", "+3V3", "NC", "+1V2"], 13.0, 37.0, "C236672", "1.2V OV2640 DVDD LDO"),
    ]
    for ref, val, nets, lx, ly, lcsc, desc in ldo_placements:
        pcb.add_footprint("Package_TO_SOT_SMD:SOT-23-5", ref, val, lx, ly, 0, "B.Cu", "smd",
                          pads_sot23_5(nets), lines=lines_box(2.9, 1.6, "B.SilkS"))
        bom_rows.append((ref, val, "SOT-23-5", lcsc, desc))
        cpl_rows.append((ref, lx, ly, 0, "bottom"))

    # LiPo 2-pin JST-PH (J2) rotated 90 deg at x=58.5, y=134.5 (clears U3 and H4)
    pcb.add_footprint("Connector_JST:JST_PH_B2B-PH-SM4-TB_1x02-1MP_P2.00mm_Vertical", "J2", "LiPo_2P",
                      58.5, 134.5, 90, "B.Cu", "smd",
                      [("1", "smd", "rect", -1.0, 0, 1.2, 2.2, ["F.Cu", "F.Paste", "F.Mask"], "VBAT", None),
                       ("2", "smd", "rect",  1.0, 0, 1.2, 2.2, ["F.Cu", "F.Paste", "F.Mask"], "GND", None)],
                      lines=lines_box(6.0, 4.5, "B.SilkS"))
    bom_rows.append(("J2", "B2B-PH-SM4-TB", "JST-PH-2P-SMD", "C160352", "LiPo battery connector"))
    cpl_rows.append(("J2", 58.5, 134.5, 90, "bottom"))

    # Side-edge switches on B.Cu left edge (x = 2.5 mm)
    pcb.add_footprint("Casio991MS:SW_Slide_SMD", "SW1", "SW_PWR", 2.5, 65.0, 90, "B.Cu", "smd",
                      [("1", "smd", "rect", -2.5, 0, 1.0, 1.2, ["F.Cu", "F.Paste", "F.Mask"], "VSYS", None),
                       ("2", "smd", "rect",  0.0, 0, 1.0, 1.2, ["F.Cu", "F.Paste", "F.Mask"], "LDO_3V3_EN", None),
                       ("3", "smd", "rect",  2.5, 0, 1.0, 1.2, ["F.Cu", "F.Paste", "F.Mask"], "GND", None)],
                      lines=lines_box(6.7, 2.6, "B.SilkS"))
    bom_rows.append(("SW1", "JS102011SAQN", "SW-Slide-SMD", "C221660", "Main power slide switch"))
    cpl_rows.append(("SW1", 2.5, 65.0, 90, "bottom"))

    for ref, net, sy, desc in [("SW2", "ESP_EN", 76.0, "Reset switch"), ("SW3", "ESP_BOOT", 84.0, "Boot/Download switch")]:
        pcb.add_footprint("Button_Switch_SMD:SW_SPST_PTS810", ref, ref, 3.0, sy, 90, "B.Cu", "smd",
                          [("1", "smd", "rect", -1.6, 0, 1.0, 1.0, ["F.Cu", "F.Paste", "F.Mask"], net, None),
                           ("2", "smd", "rect",  1.6, 0, 1.0, 1.0, ["F.Cu", "F.Paste", "F.Mask"], "GND", None)],
                          lines=lines_box(4.2, 3.2, "B.SilkS"))
        bom_rows.append((ref, "TS-1187A-B-A-B", "SMD-4.2x3.2", "C318884", desc))
        cpl_rows.append((ref, 3.0, sy, 90, "bottom"))

    pcb.add_footprint("Connector_PinHeader_2.54mm:PinHeader_1x03_P2.54mm_Vertical", "J3", "UART_DBG",
                      64.5, 78.0, 90, "B.Cu", "through_hole exclude_from_pos_files",
                      [("1", "thru_hole", "rect", -2.54, 0, 1.7, 1.7, ["*.Cu", "*.Mask"], "UART_TX", 1.0),
                       ("2", "thru_hole", "circle", 0.0,  0, 1.7, 1.7, ["*.Cu", "*.Mask"], "UART_RX", 1.0),
                       ("3", "thru_hole", "circle", 2.54, 0, 1.7, 1.7, ["*.Cu", "*.Mask"], "GND", 1.0)],
                      lines=lines_box(7.8, 2.54, "B.SilkS"))

    # 6. Passives (0603) neatly grouped near their ICs on B.Cu
    passives = [
        # USB & Charger passives (well-spaced >= 3.5mm X, >= 2.2mm Y)
        ("R1",  "5.1k",  "USB_CC1",     "GND",          12.0, 131.0, "C23186",  "USB-C CC1 pull-down"),
        ("R2",  "5.1k",  "USB_CC2",     "GND",          16.0, 131.0, "C23186",  "USB-C CC2 pull-down"),
        ("R3",  "2.4k",  "TP_PROG",     "GND",          24.5, 134.5, "C22940",  "TP4056 500mA charge prog"),
        ("R4",  "1k",    "+5V_VBUS",    "LED_CHRG_A",   24.5, 132.0, "C21190",  "CHRG LED resistor"),
        ("D2",  "RED",   "LED_CHRG_N",  "LED_CHRG_A",   24.5, 129.8, "C2286",   "Charging LED (Red)"),
        ("R5",  "1k",    "+5V_VBUS",    "LED_STDBY_A",  36.5, 132.0, "C21190",  "STDBY LED resistor"),
        ("D3",  "GREEN", "LED_STDBY_N", "LED_STDBY_A",  36.5, 129.8, "C2289",   "Charge full LED (Green)"),
        ("C1",  "10uF",  "+5V_VBUS",    "GND",          24.5, 137.0, "C19702",  "VBUS 10uF decouple"),
        ("C2",  "10uF",  "VBAT",        "GND",          36.5, 137.0, "C19702",  "VBAT 10uF decouple"),
        ("R6",  "100k",  "+5V_VBUS",    "GND",          47.2, 131.2, "C25803",  "Power-path gate pull-down"),
        ("R7",  "100k",  "LDO_3V3_EN",  "GND",          52.8, 131.2, "C25803",  "3.3V LDO EN pull-down"),
        ("C3",  "10uF",  "VSYS",        "GND",          42.0, 137.5, "C19702",  "VSYS 10uF decouple"),
        ("C4",  "100nF", "VSYS",        "GND",          47.2, 137.5, "C14663",  "VSYS 100nF decouple"),
        ("C5",  "10uF",  "+3V3",        "GND",          52.8, 137.5, "C19702",  "3.3V LDO output 10uF"),
        ("C6",  "100nF", "+3V3",        "GND",          56.8, 131.2, "C14663",  "3.3V LDO output 100nF"),
        # OV2640 LDO & camera passives (clear below J4 fanout y=24.5..29.5)
        ("C7",  "1uF",   "+2V8",        "GND",          12.0, 27.5,  "C15849",  "2.8V AVDD cap"),
        ("C8",  "100nF", "+2V8",        "GND",          12.0, 41.5,  "C14663",  "2.8V AVDD bypass"),
        ("C9",  "1uF",   "+1V2",        "GND",          16.5, 41.5,  "C15849",  "1.2V DVDD cap"),
        ("C10", "100nF", "+1V2",        "GND",          21.0, 41.5,  "C14663",  "1.2V DVDD bypass"),
        ("R16", "10k",   "+3V3",        "CAM_RESET",    24.0, 30.5,  "C25804",  "OV2640 RESET pull-up"),
        ("C15", "100nF", "CAM_RESET",   "GND",          28.5, 30.5,  "C14663",  "OV2640 RESET RC cap"),
        ("R17", "10k",   "CAM_PWDN",    "GND",          33.0, 30.5,  "C25804",  "OV2640 PWDN pull-down"),
        ("C16", "100nF", "+2V8",        "GND",          24.0, 34.0,  "C14663",  "OV2640 AVDD decouple"),
        ("C17", "100nF", "+1V2",        "GND",          28.5, 34.0,  "C14663",  "OV2640 DVDD decouple"),
        ("C18", "100nF", "+3V3",        "GND",          33.0, 34.0,  "C14663",  "OV2640 DOVDD decouple"),
        ("R14", "4.7k",  "+3V3",        "CAM_SIOD",     25.5, 37.5,  "C23162",  "SCCB SIOD pull-up"),
        ("R15", "4.7k",  "+3V3",        "CAM_SIOC",     30.0, 37.5,  "C23162",  "SCCB SIOC pull-up"),
        # ESP32 & MCP23017 passives (y = 39.5 leaves wide 9mm routing channel below U1)
        ("R8",  "10k",   "+3V3",        "ESP_EN",       40.0, 39.5,  "C25804",  "ESP32 EN pull-up"),
        ("C11", "1uF",   "ESP_EN",      "GND",          44.5, 39.5,  "C15849",  "ESP32 EN RC cap"),
        ("R9",  "10k",   "+3V3",        "ESP_BOOT",     49.0, 39.5,  "C25804",  "ESP32 BOOT pull-up"),
        ("C12", "10uF",  "+3V3",        "GND",          53.5, 39.5,  "C19702",  "ESP32 3V3 bulk cap"),
        ("C13", "100nF", "+3V3",        "GND",          58.0, 39.5,  "C14663",  "ESP32 3V3 bypass"),
        ("R10", "100k",  "VBAT",        "BAT_ADC",      56.8, 129.0, "C25803",  "Battery ADC divider top"),
        ("R11", "100k",  "BAT_ADC",     "GND",          61.0, 129.0, "C25803",  "Battery ADC divider bot"),
        ("C14", "100nF", "BAT_ADC",     "GND",          61.0, 131.2, "C14663",  "Battery ADC filter"),
        ("R12", "4.7k",  "+3V3",        "I2C_SDA",      18.0, 91.5,  "C23162",  "I2C SDA pull-up"),
        ("R13", "4.7k",  "+3V3",        "I2C_SCL",      18.0, 93.5,  "C23162",  "I2C SCL pull-up"),
        ("C19", "100nF", "+3V3",        "GND",          18.0, 95.5,  "C14663",  "MCP23017 decouple"),
    ]
    for ref, val, n1, n2, px, py, lcsc, desc in passives:
        pkg = "0603"
        fp = (
            "LED_SMD:LED_0603_1608Metric" if ref in ("D2", "D3")
            else ("Capacitor_SMD:C_0603_1608Metric" if ref.startswith("C")
                  else "Resistor_SMD:R_0603_1608Metric")
        )
        pcb.add_footprint(fp, ref, val, px, py, 0, "B.Cu", "smd", pads_0603(n1, n2), lines=lines_box(2.2, 1.2, "B.SilkS"))
        bom_rows.append((ref, val, pkg, lcsc, desc))
        cpl_rows.append((ref, px, py, 0, "bottom"))

    # Bottom GND Copper Zone (respecting antenna keepout automatically in KiCad)
    pcb.add_copper_zone("GND", "B.Cu", outline)

    # Run 2-layer A* router across all 111 active nets & generate SVG preview
    holes = [(5.0, 42.5, 1.1), (63.0, 42.5, 1.1), (5.0, 134.5, 1.1), (63.0, 134.5, 1.1)]
    keypad_rects = [(kx, ky, 3.4, 3.4) for _, _, kx, ky, _, _ in KEYPAD_KEYS]
    seg_sexprs, via_sexprs, route_stats = route_pcb(
        outline=outline,
        antenna_keepout=(38.0, 0.2, 60.8, 11.5),
        holes=holes,
        keypad_rects=keypad_rects,
        pads_list=pcb.global_pads,
        nets_dict=pcb.nets,
        svg_out=ROOT_DIR / "manufacturing" / "pcb_preview.svg",
    )
    print(f"Routing: {route_stats['routed_connections']}/{route_stats['total_connections']} connections, "
          f"{route_stats['segments']} segments, {route_stats['vias']} vias, failed={len(route_stats['failed'])}")
    if route_stats["failed"]:
        from collections import Counter
        fc = Counter(n for n, _ in route_stats["failed"])
        print("  Failed by net:", dict(fc))
        for fn in route_stats["failed"][:12]:
            print("  FAILED:", fn)

    # Format net table
    net_lines = [f'  (net {nid} "{name}")' for name, nid in sorted(pcb.nets.items(), key=lambda kv: kv[1])]

    return (
        '(kicad_pcb (version 20240108) (generator "pcbnew") (generator_version "8.0")\n'
        '  (general (thickness 1.2) (legacy_teardrops no))\n'
        '  (paper "A4")\n'
        '  (title_block\n'
        '    (title "Casio fx-991MS / JS-82MS ESP32-S3 PCB")\n'
        '    (date "2026-11-29")\n'
        '    (rev "1.0")\n'
        '    (comment 1 "2-Layer 1.2mm ENIG Finish - All SMDs on B.Cu")\n'
        '  )\n'
        '  (layers\n'
        '    (0 "F.Cu" signal)\n'
        '    (31 "B.Cu" signal)\n'
        '    (32 "B.Adhes" user "B.Adhesive")\n'
        '    (33 "F.Adhes" user "F.Adhesive")\n'
        '    (34 "B.Paste" user)\n'
        '    (35 "F.Paste" user)\n'
        '    (36 "B.SilkS" user "B.Silkscreen")\n'
        '    (37 "F.SilkS" user "F.Silkscreen")\n'
        '    (38 "B.Mask" user)\n'
        '    (39 "F.Mask" user)\n'
        '    (40 "Dwgs.User" user "User.Drawings")\n'
        '    (41 "Cmts.User" user "User.Comments")\n'
        '    (44 "Edge.Cuts" user)\n'
        '    (46 "B.CrtYd" user "B.Courtyard")\n'
        '    (47 "F.CrtYd" user "F.Courtyard")\n'
        '    (48 "B.Fab" user)\n'
        '    (49 "F.Fab" user)\n'
        '  )\n'
        '  (setup\n'
        '    (pad_to_mask_clearance 0.05)\n'
        '    (allow_soldermask_bridges_in_footprints no)\n'
        '    (pcbplotparams (layerselection 0x00010fc_ffffffff) (plot_on_all_layers_selection 0x0000000_00000000))\n'
        '  )\n'
        + "\n".join(net_lines) + "\n"
        + "\n".join(pcb.graphics) + "\n"
        + "\n".join(pcb.footprints) + "\n"
        + "\n".join(seg_sexprs) + "\n"
        + "\n".join(via_sexprs) + "\n"
        + "\n".join(pcb.zones) + "\n"
        ')\n'
    )


def main():
    os.makedirs(ROOT_DIR / "manufacturing", exist_ok=True)
    bom_rows = []
    cpl_rows = []

    (ROOT_DIR / f"{PROJECT_NAME}.kicad_pro").write_text(generate_kicad_pro(), encoding="utf-8")
    (ROOT_DIR / f"{PROJECT_NAME}.kicad_sch").write_text(generate_kicad_sch(), encoding="utf-8")
    (ROOT_DIR / f"{PROJECT_NAME}.kicad_pcb").write_text(generate_kicad_pcb(bom_rows, cpl_rows), encoding="utf-8")

    # Write grouped JLCPCB BOM
    grouped_bom = {}
    for ref, val, pkg, lcsc, desc in bom_rows:
        key = (val, pkg, lcsc, desc)
        grouped_bom.setdefault(key, []).append(ref)

    with open(ROOT_DIR / "manufacturing" / "bom_jlcpcb.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["Comment", "Designator", "Footprint", "LCSC Part #", "Description"])
        for (val, pkg, lcsc, desc), refs in grouped_bom.items():
            w.writerow([val, ",".join(refs), pkg, lcsc, desc])

    with open(ROOT_DIR / "manufacturing" / "cpl_jlcpcb.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["Designator", "Mid X", "Mid Y", "Rotation", "Layer"])
        for ref, mx, my, rot, layer in cpl_rows:
            w.writerow([ref, f"{mx:.3f}mm", f"{-my:.3f}mm", f"{rot}", layer])

    print(f"Generated KiCad project in {ROOT_DIR}")


if __name__ == "__main__":
    main()
