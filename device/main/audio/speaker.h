// 喇叭播放（任务 5）
// 使用 I2S1 + MAX98357A，单声道 16-bit @16kHz。
#pragma once

#include <stddef.h>
#include <stdint.h>
#include "esp_err.h"

#ifdef __cplusplus
extern "C" {
#endif

#define SPK_SAMPLE_RATE     16000
#define SPK_BITS_PER_SAMPLE 16

esp_err_t speaker_init(void);

// 写入 PCM s16 LE 数据，阻塞直到全部写入或超时
esp_err_t speaker_write(const void *data, size_t bytes,
                        size_t *out_written, uint32_t timeout_ms);

// Play an in-memory PCM WAV file.
// Supported inputs:
// - RIFF/WAVE
// - PCM only
// - mono/stereo
// - 8-bit or 16-bit
// The data is converted to the current speaker output format (16kHz mono s16).
esp_err_t speaker_play_wav(const void *wav_data, size_t wav_size);

// 播放一个预存提示音（合成的 880Hz 蜂鸣 200ms）
esp_err_t speaker_play_beep(void);

// 写入 100ms 静音然后 disable I2S channel，防止 DMA 残留噪音
esp_err_t speaker_flush(void);

esp_err_t speaker_deinit(void);

#ifdef __cplusplus
}
#endif
