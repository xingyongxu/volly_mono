#include "mic.h"
#include "pinout.h"

#include "esp_log.h"
#include "driver/i2s_std.h"
#include "freertos/FreeRTOS.h"
#include "freertos/task.h"

static const char *TAG = "mic";

static i2s_chan_handle_t s_rx_chan = nullptr;

esp_err_t mic_init(void) {
    if (s_rx_chan) return ESP_OK;

    i2s_chan_config_t chan_cfg = I2S_CHANNEL_DEFAULT_CONFIG(I2S_NUM_0, I2S_ROLE_MASTER);
    ESP_ERROR_CHECK(i2s_new_channel(&chan_cfg, nullptr, &s_rx_chan));

    i2s_std_config_t std_cfg = {};
    std_cfg.clk_cfg = I2S_STD_CLK_DEFAULT_CONFIG(MIC_SAMPLE_RATE);
    // INMP441 数据有效位为高 24bit，配置 32bit slot 取高 16bit
    std_cfg.slot_cfg = I2S_STD_PHILIPS_SLOT_DEFAULT_CONFIG(I2S_DATA_BIT_WIDTH_32BIT,
                                                           I2S_SLOT_MODE_MONO);
    std_cfg.slot_cfg.slot_mask = I2S_STD_SLOT_LEFT;
    std_cfg.gpio_cfg.mclk = I2S_GPIO_UNUSED;
    std_cfg.gpio_cfg.bclk = (gpio_num_t)PIN_MIC_I2S_BCLK;
    std_cfg.gpio_cfg.ws   = (gpio_num_t)PIN_MIC_I2S_WS;
    std_cfg.gpio_cfg.dout = I2S_GPIO_UNUSED;
    std_cfg.gpio_cfg.din  = (gpio_num_t)PIN_MIC_I2S_DIN;
    std_cfg.gpio_cfg.invert_flags.mclk_inv = false;
    std_cfg.gpio_cfg.invert_flags.bclk_inv = false;
    std_cfg.gpio_cfg.invert_flags.ws_inv   = false;

    ESP_ERROR_CHECK(i2s_channel_init_std_mode(s_rx_chan, &std_cfg));
    ESP_ERROR_CHECK(i2s_channel_enable(s_rx_chan));

    ESP_LOGI(TAG, "microphone initialized: %dHz mono 16-bit", MIC_SAMPLE_RATE);
    return ESP_OK;
}

esp_err_t mic_read(void *buf, size_t max_bytes, size_t *out_bytes,
                   uint32_t timeout_ms) {
    if (!s_rx_chan) return ESP_ERR_INVALID_STATE;
    if (!buf || !max_bytes) return ESP_ERR_INVALID_ARG;

    // 由于 slot 是 32bit，每个采样占 4 字节，需要换算成 16bit
    size_t need_raw = (max_bytes / sizeof(int16_t)) * sizeof(int32_t);
    static int32_t s_raw[512];
    if (need_raw > sizeof(s_raw)) need_raw = sizeof(s_raw);

    size_t raw_read = 0;
    esp_err_t err = i2s_channel_read(s_rx_chan, s_raw, need_raw,
                                     &raw_read, pdMS_TO_TICKS(timeout_ms));
    if (err != ESP_OK) return err;

    int16_t *dst = (int16_t *)buf;
    size_t samples = raw_read / sizeof(int32_t);
    for (size_t i = 0; i < samples; ++i) {
        // INMP441 输出左对齐 24bit，>>14 得到约 16bit (保留少量动态余量)
        dst[i] = (int16_t)(s_raw[i] >> 14);
    }
    if (out_bytes) *out_bytes = samples * sizeof(int16_t);
    return ESP_OK;
}

esp_err_t mic_deinit(void) {
    if (!s_rx_chan) return ESP_OK;
    i2s_channel_disable(s_rx_chan);
    i2s_del_channel(s_rx_chan);
    s_rx_chan = nullptr;
    return ESP_OK;
}
