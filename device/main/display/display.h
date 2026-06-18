// OLED 屏幕显示（任务 3）
// 实现：SSD1306 128x32 单色 OLED，I²C 接口（0.91" 长条屏），使用 esp_lcd 驱动。
// 提供基本初始化、清屏、纯色填充以及简易 ASCII 文本输出。
#pragma once

#include <stdint.h>
#include "esp_err.h"

#ifdef __cplusplus
extern "C" {
#endif

#define DISPLAY_WIDTH   128
#define DISPLAY_HEIGHT  32

// 单色 OLED：0 = 灭（黑），1 = 亮（白）
#define DISPLAY_COLOR_BLACK  0
#define DISPLAY_COLOR_WHITE  1

esp_err_t display_init(void);

// 用单色（0/1）填满整屏
esp_err_t display_fill(uint8_t color);

// 在 (x, y) 用 8x8 内置字体绘制 ASCII 字符串（仅用于状态显示）
// fg/bg：0 或 1
esp_err_t display_draw_text(int x, int y, const char *text,
                            uint8_t fg, uint8_t bg);

// 在屏幕中央显示一行状态文字（自动清屏背景）
esp_err_t display_show_status(const char *text);

#ifdef __cplusplus
}
#endif
