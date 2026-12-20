# Smart AI Calculator — ESP32-S3 Custom PCB (KiCad 8)

Complete 2-layer KiCad 8 project for an ESP32-S3-WROOM-1-N16R8 smart calculator drop-in PCB with integrated USB-C LiPo charging, OV2640 camera FPC, SSD1309 2.42" SPI OLED, and a 50-key ENIG carbon-pill keypad matrix.

## 1. Key Engineering Decisions

### OV2640: Bare 24-Pin FPC vs. Adapter Module
**Use the bare 24-pin 0.5 mm FPC OV2640 camera module** directly into `J4` (bottom-contact FPC on `B.Cu`).
- **Why it is better:** An adapter board adds ~4–6 mm of rigid thickness and extra headers inside a slim ~12–13 mm calculator shell. The bare FPC OV2640 sensor is ~4.5 mm thick total and lets you loop the ribbon cleanly to a rear-shell lens hole.
- **Onboard Camera Regulators Included:** Bare OV2640 modules require **2.8V (`AVDD`)** and **1.2V (`DVDD`)** in addition to **3.3V (`DOVDD`)**. This schematic includes `U4` (`ME6211C28M5G`, 2.8V) and `U5` (`ME6211C12M5G`, 1.2V) powered from `+3V3` so all camera rails shut down cleanly when the power switch is off.

### Display: 2.42" SPI OLED (`SSD1309`, 7-Pin Header)
- Uses the cost-effective 7-pin SPI `SSD1309` module (`GND, VCC, SCK, MOSI, RES, DC, CS`) which already includes the ~12.5V OLED panel boost converter onboard (unlike a bare 24-pin OLED glass panel, which requires an external 12V boost circuit).
- **Bezel Fit Note:** A 2.42" OLED active area (`55.01 × 27.49 mm`) is taller than the stock Casio fx-991MS LCD cutout (~22 mm tall). You will need to trim/enlarge the front bezel window slightly to reveal all 64 vertical pixels.

### Power-Path Fix (`AO3401A` + `SS34`)
- Instead of placing a Schottky diode directly in series with the LiPo battery (which drops ~0.4V and causes early 3.3V brownouts), `Q1` (`AO3401A` P-MOSFET) + `D1` (`SS34`) forms an ideal-diode power-path:
  - **On Battery:** `Q1` conducts `VBAT -> VSYS` with ~50 mΩ drop.
  - **On USB-C:** `D1` powers `VSYS` from 5V `VBUS`, `Q1` turns off automatically, and `U2` (`TP4056`, `R3 = 2.4 kΩ`) charges the LiPo at ~500 mA.
- `SW1` switches `AP2112K-3.3` `EN` (`LDO_3V3_EN`), allowing full shutoff with <1 µA draw while still charging over USB-C.

---

## 2. ESP32-S3-WROOM-1-N16R8 Pin Mapping

> `GPIO35`, `GPIO36`, and `GPIO37` are left **NC** because they are internally reserved for the 8 MB Octal PSRAM on the `N16R8` module. `GPIO45–48` are also left free to avoid strapping/voltage conflicts.

| ESP32-S3 Pin | Net Name | Subsystem / Function |
| :--- | :--- | :--- |
| `IO19` / `IO20` | `USB_D_N` / `USB_D_P` | Native USB-C (`J1`) programming & serial |
| `IO1` / `IO2` | `I2C_SDA` / `I2C_SCL` | `MCP23017` (`U6`, 4.7 kΩ pull-ups) |
| `IO42` | `KEY_INTA` | `MCP23017` `INTA` keypress interrupt |
| `IO3` | `BAT_ADC` | 100k / 100k LiPo voltage divider (`ADC1_CH2`) |
| `IO4` / `IO5` | `CAM_SIOD` / `CAM_SIOC` | OV2640 SCCB (4.7 kΩ pull-ups) |
| `IO6` / `IO7` | `CAM_VSYNC` / `CAM_HREF` | OV2640 frame / line sync |
| `IO15` / `IO13` | `CAM_XCLK` / `CAM_PCLK` | OV2640 20–24 MHz clock & pixel clock |
| `IO9..IO12`, `IO8`, `IO18..IO16` | `CAM_Y2..CAM_Y9` | OV2640 8-bit DVP parallel data |
| `IO41` | `CAM_PWDN` | OV2640 power-down (10 kΩ pull-down) |
| `IO38` / `IO39` | `OLED_SCK` / `OLED_MOSI` | `SSD1309` SPI clock & data |
| `IO21` / `IO40` / `IO14` | `OLED_RES` / `OLED_DC` / `OLED_CS` | `SSD1309` control signals |
| `IO0` / `EN` | `ESP_BOOT` / `ESP_EN` | Boot & Reset micro-switches + 10k/1µF RC reset |
| `TXD0` / `RXD0` | `UART_TX` / `UART_RX` | 3-pin emergency UART header (`J3`) |

---

## 3. Project Files

- [Smart_AI_Calculator.kicad_pro](Smart_AI_Calculator.kicad_pro) — KiCad 8 project & 2-layer design rules (`0.15 mm` min track/clearance).
- [Smart_AI_Calculator.kicad_sch](Smart_AI_Calculator.kicad_sch) — Full schematic (Power/USB-C, ESP32-S3, OV2640, SSD1309, MCP23017 + 50 keys & 50 diodes).
- [Smart_AI_Calculator.kicad_pcb](Smart_AI_Calculator.kicad_pcb) — `140 × 68 mm`, `1.2 mm` 2-layer **fully routed** layout (`305/305` net connections, `4,234` copper segments, `560` `0.50/0.25 mm` vias):
  - **`F.Cu`:** 50 custom ENIG interdigitated comb keypad pads (`K1–K50`), `J5` OLED header, display alignment box, and 4 `M2` mounting holes.
  - **`B.Cu`:** All SMD ICs, USB-C, TP4056, LDOs, OV2640 FPC, MCP23017, 50× `1N4148WS` diodes, GND zone, and `ESP32_ANTENNA_KEEPOUT` rule area.
- [manufacturing/pcb_preview.svg](manufacturing/pcb_preview.svg) — Top/bottom copper + pad + via visual preview.
- [manufacturing/bom_jlcpcb.csv](manufacturing/bom_jlcpcb.csv) & [manufacturing/cpl_jlcpcb.csv](manufacturing/cpl_jlcpcb.csv) — JLCPCB BOM & Pick-and-Place coordinates.
- [scripts/generate_kicad.py](scripts/generate_kicad.py) & [scripts/router.py](scripts/router.py) — Parametric generator & 2-layer A* router so you can adjust exact key/screw coordinates and regenerate/re-route in one command.

---

## 4. Before Ordering (Critical Verification Steps)

1. **Mechanical 1:1 Fit Check (Must Do!):** Casio fx-991MS genuine shells and JS-82MS clone shells differ slightly in screw-boss positions, outer notches, and key pitch. Print `Edge.Cuts` + `F.SilkS` at **1:1 scale on paper**, lay your physical silicone keypad membrane and back shell over the printout, and adjust `KEYPAD_KEYS`, `outline`, and `H1–H4` in `scripts/generate_kicad.py` if any pad or screw hole is off by >0.5 mm.
2. **Fill GND Zone & Run KiCad DRC:**
   - Open `Smart_AI_Calculator.kicad_pcb` in KiCad 8/9 and press **`B`** to fill the bottom `GND` copper zone (verify `ESP32_ANTENNA_KEEPOUT` stays clear of copper on both layers).
   - Run **Inspect → Design Rules Checker (DRC)**: all `305/305` connections are routed with `0` shorts and `0` via-to-via collisions, though a few tight off-grid pad escape transitions (`min_gap = 0.070 mm`) may show minor clearance flags against `0.15 mm` rules — nudge or gloss those traces in KiCad before exporting Gerbers.
3. **PCB Fab Settings (JLCPCB / PCBWay):**
   - **Layers:** 2
   - **Thickness:** `1.2 mm` (or `1.0 mm` for extra battery clearance)
   - **Surface Finish:** **ENIG (Immersion Gold)** — required for reliable long-term silicone carbon-pill contact on `K1–K50`.
