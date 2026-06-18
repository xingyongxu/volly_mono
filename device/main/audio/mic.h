// 麦克风采集（任务 4）
// 使用 ESP-IDF v5.5 新版 esp_driver_i2s 标准模式，单声道 16-bit @16kHz。
// 适配 INMP441 等 I2S 数字 MEMS 麦克风（实际数据为 24bit 高位有效，通过 SLOT 配置取高 16 位）。
#pragma once

#include <stddef.h>
#include <stdint.h>
#include "esp_err.h"

#ifdef __cplusplus
extern "C" {
#endif

#define MIC_SAMPLE_RATE     16000
#define MIC_BITS_PER_SAMPLE 16
#define MIC_CHANNELS        1

esp_err_t mic_init(void);

// 阻塞读取最多 max_bytes 字节 PCM (s16 LE)，返回实际读取字节数
esp_err_t mic_read(void *buf, size_t max_bytes, size_t *out_bytes,
                   uint32_t timeout_ms);

esp_err_t mic_deinit(void);

#ifdef __cplusplus
}
#endif
