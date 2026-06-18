#include "display.h"
#include "pinout.h"

#include <string.h>
#include <stdlib.h>

#include "esp_log.h"
#include "driver/gpio.h"
#include "driver/i2c_master.h"
#include "esp_lcd_panel_io.h"
#include "esp_lcd_panel_vendor.h"
#include "esp_lcd_panel_ops.h"
#include "esp_lcd_panel_ssd1306.h"

static const char *TAG = "display";

// SSD1306 I²C 配置
#define LCD_I2C_PORT       I2C_NUM_0
#define LCD_PIXEL_CLOCK_HZ (400 * 1000)   // 400kHz Fast Mode
#define LCD_CMD_BITS       8
#define LCD_PARAM_BITS     8

static i2c_master_bus_handle_t s_i2c_bus = nullptr;
static esp_lcd_panel_io_handle_t s_io = nullptr;
static esp_lcd_panel_handle_t s_panel = nullptr;
static bool s_display_disabled = false;

// 帧缓冲：page-addressed，每字节代表一列上 8 个垂直像素（bit0=top）
// 128 列 x (32/8=4) 页 = 512 字节
static uint8_t s_fb[DISPLAY_WIDTH * (DISPLAY_HEIGHT / 8)];

// 8x8 ASCII 字体（与原版本相同子集，状态显示足够）
static const uint8_t kFont8x8[96][8] = {
    // 0x20 ' '
    {0,0,0,0,0,0,0,0},
    // 0x21 '!'
    {0x18,0x18,0x18,0x18,0x00,0x18,0x00,0x00},
    // 0x22 ~ 0x2F: 全部填空（简化）
    {0,0,0,0,0,0,0,0},{0,0,0,0,0,0,0,0},{0,0,0,0,0,0,0,0},{0,0,0,0,0,0,0,0},
    {0,0,0,0,0,0,0,0},{0,0,0,0,0,0,0,0},{0,0,0,0,0,0,0,0},{0,0,0,0,0,0,0,0},
    {0,0,0,0,0,0,0,0},{0,0,0,0,0,0,0,0},{0,0,0,0,0,0,0,0},{0,0,0,0,0,0,0,0},
    {0,0,0,0,0,0,0,0},{0,0,0,0,0,0,0,0},
    // 0x30 '0'
    {0x3C,0x66,0x6E,0x76,0x66,0x66,0x3C,0x00},
    // 0x31 '1'
    {0x18,0x38,0x18,0x18,0x18,0x18,0x7E,0x00},
    // 0x32 '2'
    {0x3C,0x66,0x06,0x1C,0x30,0x66,0x7E,0x00},
    // 0x33 '3'
    {0x3C,0x66,0x06,0x1C,0x06,0x66,0x3C,0x00},
    // 0x34 '4'
    {0x0C,0x1C,0x3C,0x6C,0x7E,0x0C,0x0C,0x00},
    // 0x35 '5'
    {0x7E,0x60,0x7C,0x06,0x06,0x66,0x3C,0x00},
    // 0x36 '6'
    {0x1C,0x30,0x60,0x7C,0x66,0x66,0x3C,0x00},
    // 0x37 '7'
    {0x7E,0x06,0x0C,0x18,0x30,0x30,0x30,0x00},
    // 0x38 '8'
    {0x3C,0x66,0x66,0x3C,0x66,0x66,0x3C,0x00},
    // 0x39 '9'
    {0x3C,0x66,0x66,0x3E,0x06,0x0C,0x38,0x00},
    // 0x3A ':'
    {0x00,0x18,0x18,0x00,0x00,0x18,0x18,0x00},
    // 0x3B ~ 0x40
    {0,0,0,0,0,0,0,0},{0,0,0,0,0,0,0,0},{0,0,0,0,0,0,0,0},
    {0,0,0,0,0,0,0,0},{0,0,0,0,0,0,0,0},{0,0,0,0,0,0,0,0},
    // 0x41 'A'
    {0x18,0x3C,0x66,0x66,0x7E,0x66,0x66,0x00},
    // 0x42 'B'
    {0x7C,0x66,0x66,0x7C,0x66,0x66,0x7C,0x00},
    // 0x43 'C'
    {0x3C,0x66,0x60,0x60,0x60,0x66,0x3C,0x00},
    // 0x44 'D'
    {0x78,0x6C,0x66,0x66,0x66,0x6C,0x78,0x00},
    // 0x45 'E'
    {0x7E,0x60,0x60,0x78,0x60,0x60,0x7E,0x00},
    // 0x46 'F'
    {0x7E,0x60,0x60,0x78,0x60,0x60,0x60,0x00},
    // 0x47 'G'
    {0x3C,0x66,0x60,0x6E,0x66,0x66,0x3C,0x00},
    // 0x48 'H'
    {0x66,0x66,0x66,0x7E,0x66,0x66,0x66,0x00},
    // 0x49 'I'
    {0x3C,0x18,0x18,0x18,0x18,0x18,0x3C,0x00},
    // 0x4A 'J'
    {0x1E,0x0C,0x0C,0x0C,0x0C,0x6C,0x38,0x00},
    // 0x4B 'K'
    {0x66,0x6C,0x78,0x70,0x78,0x6C,0x66,0x00},
    // 0x4C 'L'
    {0x60,0x60,0x60,0x60,0x60,0x60,0x7E,0x00},
    // 0x4D 'M'
    {0x63,0x77,0x7F,0x6B,0x63,0x63,0x63,0x00},
    // 0x4E 'N'
    {0x66,0x76,0x7E,0x7E,0x6E,0x66,0x66,0x00},
    // 0x4F 'O'
    {0x3C,0x66,0x66,0x66,0x66,0x66,0x3C,0x00},
    // 0x50 'P'
    {0x7C,0x66,0x66,0x7C,0x60,0x60,0x60,0x00},
    // 0x51 'Q'
    {0x3C,0x66,0x66,0x66,0x66,0x3C,0x0E,0x00},
    // 0x52 'R'
    {0x7C,0x66,0x66,0x7C,0x78,0x6C,0x66,0x00},
    // 0x53 'S'
    {0x3C,0x66,0x60,0x3C,0x06,0x66,0x3C,0x00},
    // 0x54 'T'
    {0x7E,0x18,0x18,0x18,0x18,0x18,0x18,0x00},
    // 0x55 'U'
    {0x66,0x66,0x66,0x66,0x66,0x66,0x3C,0x00},
    // 0x56 'V'
    {0x66,0x66,0x66,0x66,0x66,0x3C,0x18,0x00},
    // 0x57 'W'
    {0x63,0x63,0x63,0x6B,0x7F,0x77,0x63,0x00},
    // 0x58 'X'
    {0x66,0x66,0x3C,0x18,0x3C,0x66,0x66,0x00},
    // 0x59 'Y'
    {0x66,0x66,0x66,0x3C,0x18,0x18,0x18,0x00},
    // 0x5A 'Z'
    {0x7E,0x06,0x0C,0x18,0x30,0x60,0x7E,0x00},
    // 其余位置全部填空
};

static inline const uint8_t* font_glyph(char c) {
    unsigned ch = (unsigned char)c;
    if (ch < 0x20) ch = 0x20;
    unsigned idx = ch - 0x20;
    if (idx >= sizeof(kFont8x8) / sizeof(kFont8x8[0])) idx = 0;
    return kFont8x8[idx];
}

// 在帧缓冲中设置一个像素（page 编址）
static inline void fb_set_pixel(int x, int y, uint8_t on) {
    if ((unsigned)x >= DISPLAY_WIDTH || (unsigned)y >= DISPLAY_HEIGHT) return;
    int page = y >> 3;
    uint8_t mask = 1 << (y & 7);
    uint8_t *p = &s_fb[page * DISPLAY_WIDTH + x];
    if (on) *p |= mask;
    else    *p &= ~mask;
}

static void disable_display(const char *reason, esp_err_t err) {
    if (s_panel) {
        esp_lcd_panel_del(s_panel);
        s_panel = nullptr;
    }
    if (s_io) {
        esp_lcd_panel_io_del(s_io);
        s_io = nullptr;
    }
    if (s_i2c_bus) {
        i2c_del_master_bus(s_i2c_bus);
        s_i2c_bus = nullptr;
    }
    s_display_disabled = true;
    ESP_LOGW(TAG, "display disabled: %s (%s)", reason, esp_err_to_name(err));
}

// 把整张帧缓冲推到面板
static esp_err_t flush_full(void) {
    if (s_display_disabled || !s_panel) return ESP_OK;
    esp_err_t err = esp_lcd_panel_draw_bitmap(s_panel, 0, 0,
                                              DISPLAY_WIDTH, DISPLAY_HEIGHT, s_fb);
    if (err != ESP_OK) {
        disable_display("draw_bitmap failed", err);
        return ESP_OK;
    }
    return ESP_OK;
}

esp_err_t display_init(void) {
    if (s_panel || s_display_disabled) return ESP_OK;

    // Quick sanity signal: if SCL/SDA are stuck low, I2C init/transactions may block.
    const int scl_level = gpio_get_level((gpio_num_t)PIN_OLED_SCL);
    const int sda_level = gpio_get_level((gpio_num_t)PIN_OLED_SDA);
    ESP_LOGI(TAG, "i2c pins level scl=%d sda=%d", scl_level, sda_level);
    if (scl_level == 0 || sda_level == 0) {
        disable_display("i2c lines held low", ESP_ERR_TIMEOUT);
        return ESP_OK;
    }

    // 1. 创建 I²C master bus
    i2c_master_bus_config_t bus_cfg = {};
    bus_cfg.clk_source = I2C_CLK_SRC_DEFAULT;
    bus_cfg.i2c_port = LCD_I2C_PORT;
    bus_cfg.scl_io_num = (gpio_num_t)PIN_OLED_SCL;
    bus_cfg.sda_io_num = (gpio_num_t)PIN_OLED_SDA;
    bus_cfg.glitch_ignore_cnt = 7;
    bus_cfg.flags.enable_internal_pullup = true;
    ESP_LOGI(TAG, "i2c_new_master_bus...");
    esp_err_t err = i2c_new_master_bus(&bus_cfg, &s_i2c_bus);
    if (err != ESP_OK) {
        disable_display("i2c_new_master_bus failed", err);
        return ESP_OK;
    }

    ESP_LOGI(TAG, "i2c_master_probe addr=0x%02X...", OLED_I2C_ADDR);
    err = i2c_master_probe(s_i2c_bus, OLED_I2C_ADDR, 20);
    if (err != ESP_OK) {
        disable_display("oled probe failed", err);
        return ESP_OK;
    }

    // 2. 创建 panel IO（I²C）
    esp_lcd_panel_io_i2c_config_t io_cfg = {};
    io_cfg.dev_addr = OLED_I2C_ADDR;
    io_cfg.scl_speed_hz = LCD_PIXEL_CLOCK_HZ;
    io_cfg.control_phase_bytes = 1;
    io_cfg.dc_bit_offset = 6;
    io_cfg.lcd_cmd_bits = LCD_CMD_BITS;
    io_cfg.lcd_param_bits = LCD_PARAM_BITS;
    ESP_LOGI(TAG, "esp_lcd_new_panel_io_i2c...");
    err = esp_lcd_new_panel_io_i2c(s_i2c_bus, &io_cfg, &s_io);
    if (err != ESP_OK) {
        disable_display("new_panel_io_i2c failed", err);
        return ESP_OK;
    }

    // 3. 创建 SSD1306 面板（高度 32）
    esp_lcd_panel_ssd1306_config_t ssd_cfg = {};
    ssd_cfg.height = DISPLAY_HEIGHT;

    esp_lcd_panel_dev_config_t panel_cfg = {};
    panel_cfg.bits_per_pixel = 1;
    panel_cfg.reset_gpio_num = -1;   // 0.91" 模块通常无 RST 脚
    panel_cfg.vendor_config = &ssd_cfg;
    ESP_LOGI(TAG, "esp_lcd_new_panel_ssd1306...");
    err = esp_lcd_new_panel_ssd1306(s_io, &panel_cfg, &s_panel);
    if (err != ESP_OK) {
        disable_display("new_panel_ssd1306 failed", err);
        return ESP_OK;
    }

    ESP_LOGI(TAG, "esp_lcd_panel_reset...");
    err = esp_lcd_panel_reset(s_panel);
    if (err != ESP_OK) {
        disable_display("panel_reset failed", err);
        return ESP_OK;
    }
    ESP_LOGI(TAG, "esp_lcd_panel_init...");
    err = esp_lcd_panel_init(s_panel);
    if (err != ESP_OK) {
        disable_display("panel_init failed", err);
        return ESP_OK;
    }
    ESP_LOGI(TAG, "esp_lcd_panel_disp_on_off...");
    err = esp_lcd_panel_disp_on_off(s_panel, true);
    if (err != ESP_OK) {
        disable_display("panel_disp_on_off failed", err);
        return ESP_OK;
    }

    ESP_LOGI(TAG, "SSD1306 OLED initialized (%dx%d) on I2C SCL=%d SDA=%d addr=0x%02X",
             DISPLAY_WIDTH, DISPLAY_HEIGHT,
             PIN_OLED_SCL, PIN_OLED_SDA, OLED_I2C_ADDR);

    // Do not force a full-screen flush during boot. Some panels acknowledge init
    // commands but become unstable on the first full framebuffer write; we defer
    // the first flush to the real status update path and auto-disable on failure.
    memset(s_fb, 0x00, sizeof(s_fb));
    return ESP_OK;
}

esp_err_t display_fill(uint8_t color) {
    if (s_display_disabled || !s_panel) return ESP_OK;
    memset(s_fb, color ? 0xFF : 0x00, sizeof(s_fb));
    return flush_full();
}

esp_err_t display_draw_text(int x, int y, const char *text,
                            uint8_t fg, uint8_t bg) {
    if (!text) return ESP_ERR_INVALID_ARG;
    if (s_display_disabled || !s_panel) return ESP_OK;

    const int kCharW = 8, kCharH = 8;
    int cur_x = x;
    int cur_y = y;
    while (*text) {
        char c = *text++;
        if (c == '\n') {
            cur_x = x;
            cur_y += kCharH;
            if (cur_y + kCharH > DISPLAY_HEIGHT) break;
            continue;
        }
        if (cur_x + kCharW > DISPLAY_WIDTH) {
            cur_x = x;
            cur_y += kCharH;
            if (cur_y + kCharH > DISPLAY_HEIGHT) break;
        }

        const uint8_t *g = font_glyph(c);
        for (int row = 0; row < kCharH; ++row) {
            uint8_t bits = g[row];
            for (int col = 0; col < kCharW; ++col) {
                bool on = bits & (0x80 >> col);
                fb_set_pixel(cur_x + col, cur_y + row, on ? fg : bg);
            }
        }
        cur_x += kCharW;
    }
    return flush_full();
}

esp_err_t display_show_status(const char *text) {
    if (s_display_disabled || !s_panel) return ESP_OK;
    // 先清空帧缓冲（不立即刷新，等绘字后一次刷）
    memset(s_fb, 0x00, sizeof(s_fb));
    if (!text) return flush_full();

    // 8x8 字体居中显示
    const int kCharW = 8, kCharH = 8;
    int len = strlen(text);
    int total_w = len * kCharW;
    if (total_w > DISPLAY_WIDTH) total_w = DISPLAY_WIDTH;
    int x = (DISPLAY_WIDTH - total_w) / 2;
    if (x < 0) x = 0;
    int y = (DISPLAY_HEIGHT - kCharH) / 2;

    int cur_x = x;
    while (*text && cur_x + kCharW <= DISPLAY_WIDTH) {
        const uint8_t *g = font_glyph(*text++);
        for (int row = 0; row < kCharH; ++row) {
            uint8_t bits = g[row];
            for (int col = 0; col < kCharW; ++col) {
                bool on = bits & (0x80 >> col);
                fb_set_pixel(cur_x + col, y + row, on ? 1 : 0);
            }
        }
        cur_x += kCharW;
    }
    return flush_full();
}
