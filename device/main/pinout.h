// ESP32-S3 GPIO 引脚分配 (任务 2)
// 详细硬件连接文档见 docs/hardware_pinout.md
//
// 设计原则：
//   - 避开 GPIO0/3/45/46 等 strapping 引脚
//   - 避开 PSRAM/Flash 占用的 GPIO26~32 (Octal PSRAM)
//   - 串口 UART0 默认占用 GPIO43(TX) / GPIO44(RX)
//   - 所有引脚均无冲突（在 board.cc 中通过 static_assert 校验）
//
// 这里使用整数常量而非 GPIO_NUM_x 枚举，避免在不引入 driver/gpio.h
// 的源文件中产生编译依赖；调用 ESP-IDF API 时会自动隐式转换。
#pragma once

// ============ I2S0: 麦克风 (INMP441 / MEMS) ============
#define PIN_MIC_I2S_BCLK    4
#define PIN_MIC_I2S_WS      5
#define PIN_MIC_I2S_DIN     6

// ============ I2S1: 喇叭 (MAX98357A 功放) ============
#define PIN_SPK_I2S_BCLK    15
#define PIN_SPK_I2S_LRC     16
#define PIN_SPK_I2S_DOUT    7

// ============ I2C0: OLED 屏幕 (SSD1306 128x32, 0.91") ============
#define PIN_OLED_SCL        40
#define PIN_OLED_SDA        41
#define OLED_I2C_ADDR       0x3C

// ============ 舵机 (PWM via LEDC) ============
#define PIN_SERVO_1         17
#define PIN_SERVO_2         18

// ============ 预留 / 用户按键 ============
#define PIN_USER_BUTTON     0    // BOOT 键，可用作用户按键
