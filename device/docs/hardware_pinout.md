# ESP32-S3 硬件连接文档（阶段一）

> 任务 2：GPIO 引脚分配与硬件连接
> 引脚定义统一维护于 `main/pinout.h`。

## 1. 设计原则

- 目标芯片：**ESP32-S3-N16R8 (WROOM-1)**，16MB Flash + 8MB Octal PSRAM。
- 避开以下引脚：
  - **Strapping**：GPIO0、GPIO3、GPIO45、GPIO46（仅在必要时复用 GPIO0 作 BOOT/用户键）。
  - **Flash/PSRAM 复用**：当使用 Octal PSRAM 时，GPIO26 ~ GPIO32 不可用作普通 IO。
  - **USB-JTAG**：GPIO19、GPIO20（如要保留 USB CDC，则避免占用）。
  - **UART0 串口**：GPIO43(TX)、GPIO44(RX) 仅做日志，不作他用。
- 所有外设引脚已经过排查，**无冲突**。

## 2. 总览

| 外设 | 接口 | 引脚 | 说明 |
| --- | --- | --- | --- |
| 麦克风 (INMP441) | I2S0 | BCLK=4 / WS=5 / DIN=6 | 数字 MEMS，标准 I2S 模式 |
| 喇叭 (MAX98357A) | I2S1 | BCLK=15 / LRC=16 / DOUT=7 | I2S DAC + 3W 功放 |
| OLED 屏幕 (SSD1306, 0.91") | I2C0 | SCL=40 / SDA=41 | 128×32 单色，I²C 地址 0x3C |
| 舵机 1 | LEDC PWM | GPIO17 | 50Hz，0.5~2.5ms 脉宽 |
| 舵机 2 | LEDC PWM | GPIO18 | 同上 |
| 用户按键 | GPIO 输入 | GPIO0 | 复用 BOOT，下拉按下 |

## 3. 接线表

### 3.1 麦克风 INMP441

| 模块脚 | ESP32-S3 | 备注 |
| --- | --- | --- |
| VDD | 3V3 | |
| GND | GND | |
| L/R | GND | 选择左声道（与代码一致） |
| WS  | GPIO5 | I2S 帧同步 |
| SCK | GPIO4 | I2S 位时钟 |
| SD  | GPIO6 | 数据输入 |

### 3.2 喇叭 MAX98357A

| 模块脚 | ESP32-S3 | 备注 |
| --- | --- | --- |
| VIN | 5V (推荐) 或 3V3 | 5V 输出更大 |
| GND | GND | |
| BCLK | GPIO15 | |
| LRC  | GPIO16 | |
| DIN  | GPIO7  | |
| GAIN | 悬空 (默认 9dB) | |
| SD   | 悬空 (始终开启) | |

### 3.3 OLED 屏幕 SSD1306 (0.91", 128×32, I²C 4-Pin)

| 模块脚 | ESP32-S3 | 备注 |
| --- | --- | --- |
| VCC | 3V3 | 模块自带升压，3.3V 即可 |
| GND | GND | |
| SCL | GPIO40 | I²C 时钟，模块多自带上拉电阻 |
| SDA | GPIO41 | I²C 数据 |

> I²C 地址：默认 `0x3C`（部分模块为 `0x3D`，可在 `pinout.h` 中修改 `OLED_I2C_ADDR`）。
> 总线速率：400kHz Fast Mode。如线长较长可降到 100kHz。

### 3.4 舵机 (SG90 / MG90S)

| 舵机线 | ESP32-S3 | 备注 |
| --- | --- | --- |
| VCC (红) | 外部 5V | **不可使用 ESP32-S3 的 3V3 供电** |
| GND (棕) | 外部 GND（与 ESP32 共地） | |
| SIG (黄) | GPIO17 / GPIO18 | LEDC PWM 50Hz |

> ⚠ 舵机瞬时电流大，建议使用独立 5V 电源 + 0.1uF/470uF 滤波电容。

## 4. 电源建议

- USB 5V → AMS1117/LDO → 3V3 给 ESP32-S3、麦克风、屏幕。
- 喇叭 + 舵机建议从 5V 直接供电，避免 3V3 LDO 带不动。
- 共地是必须的。

## 5. 引脚冲突自检

阶段一在编译期通过 `pinout.h` 中的常量集中维护。代码中可加入静态断言（已在 `board.cc` 中实现）确保任意两个外设引脚不重复。

## 6. 完整接线速查（一图流）

### 6.1 按 GPIO 编号

```
GPIO0  → BOOT/用户按键（按下接 GND）
GPIO4  → INMP441 SCK   (麦克风 BCLK)
GPIO5  → INMP441 WS    (麦克风 LRCLK)
GPIO6  → INMP441 SD    (麦克风数据)
GPIO7  → MAX98357A DIN (喇叭数据)
GPIO15 → MAX98357A BCLK
GPIO16 → MAX98357A LRC
GPIO17 → 舵机 1 信号(黄)
GPIO18 → 舵机 2 信号(黄)
GPIO40 → SSD1306 SCL   (OLED I²C 时钟)
GPIO41 → SSD1306 SDA   (OLED I²C 数据)
GPIO43 → UART0 TX      (串口日志，勿占用)
GPIO44 → UART0 RX      (串口日志，勿占用)
```

### 6.2 按模块

| 模块 | 模块脚 | ESP32-S3 | 电源 |
| --- | --- | --- | --- |
| **INMP441 麦克风** | SCK | GPIO4 | VDD→3V3, GND→GND |
| | WS | GPIO5 | |
| | SD | GPIO6 | |
| | L/R | GND | 选左声道 |
| **MAX98357A 喇叭** | BCLK | GPIO15 | VIN→5V（推荐）, GND→GND |
| | LRC | GPIO16 | GAIN/SD 悬空 |
| | DIN | GPIO7 | |
| **SSD1306 OLED (0.91")** | SCL | GPIO40 | VCC→3V3, GND→GND |
| | SDA | GPIO41 | I²C 地址 0x3C |
| **舵机 1 (SG90)** | 信号(黄) | GPIO17 | VCC(红)→外部 5V |
| | | | GND(棕)→与 ESP32 共地 |
| **舵机 2 (SG90)** | 信号(黄) | GPIO18 | 同上 |
| **用户按键（可选）** | — | GPIO0 | 复用 BOOT，按下接 GND |

### 6.3 电源分配速查

| 电源轨 | 接哪些 |
| --- | --- |
| **3V3** | ESP32-S3 / INMP441 / SSD1306 OLED |
| **5V**  | MAX98357A / 两个舵机（强烈建议外部独立 5V） |
| **GND** | 所有模块共地（**必须**） |

### 6.4 注意事项

1. ⚠ 舵机瞬时电流大，**不要从 ESP32 板载 5V 直接供电**；建议外接 5V 电源 + 0.1µF/470µF 滤波，并与 ESP32 共地。
2. INMP441 的 L/R 必须接 GND（代码读左声道；接 VDD 会读到右声道→数据为 0）。
3. SSD1306 模块多自带 4.7kΩ 上拉电阻，无需另加；线长 >20cm 可把 I²C 速率降到 100kHz。
4. MAX98357A 接 5V 时输出更大；如只接 3V3 也能工作，但音量明显偏小。
5. 严格避开：GPIO19/20（USB-JTAG）、GPIO26~32（Octal PSRAM）、GPIO45/46（strapping）、GPIO43/44（UART0）。

