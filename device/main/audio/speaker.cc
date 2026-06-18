#include "speaker.h"
#include "pinout.h"

#include <algorithm>
#include <cstdint>
#include <math.h>
#include <string.h>

#include "esp_log.h"
#include "driver/i2s_std.h"
#include "freertos/FreeRTOS.h"
#include "freertos/task.h"

static const char *TAG = "speaker";

static i2s_chan_handle_t s_tx_chan = nullptr;
static bool s_tx_enabled = false;

namespace {

struct WavPcmView {
    uint16_t audio_format = 0;
    uint16_t num_channels = 0;
    uint32_t sample_rate = 0;
    uint16_t bits_per_sample = 0;
    const uint8_t *data = nullptr;
    size_t data_size = 0;
};

static inline uint16_t ReadLe16(const uint8_t *p) {
    return static_cast<uint16_t>(p[0] | (p[1] << 8));
}

static inline uint32_t ReadLe32(const uint8_t *p) {
    return static_cast<uint32_t>(p[0] | (p[1] << 8) | (p[2] << 16) | (p[3] << 24));
}

esp_err_t ParsePcmWav(const uint8_t *wav, size_t size, WavPcmView *out) {
    if (wav == nullptr || out == nullptr || size < 44) {
        return ESP_ERR_INVALID_ARG;
    }
    if (memcmp(wav, "RIFF", 4) != 0 || memcmp(wav + 8, "WAVE", 4) != 0) {
        return ESP_ERR_NOT_SUPPORTED;
    }

    WavPcmView view{};
    size_t offset = 12;
    bool found_fmt = false;
    bool found_data = false;
    while (offset + 8 <= size) {
        const uint8_t *chunk = wav + offset;
        const uint32_t chunk_size = ReadLe32(chunk + 4);
        const size_t payload_offset = offset + 8;
        const size_t next_offset = payload_offset + chunk_size + (chunk_size & 1U);
        if (next_offset > size) {
            return ESP_ERR_INVALID_SIZE;
        }
        if (memcmp(chunk, "fmt ", 4) == 0) {
            if (chunk_size < 16) {
                return ESP_ERR_INVALID_RESPONSE;
            }
            const uint8_t *fmt = wav + payload_offset;
            view.audio_format = ReadLe16(fmt + 0);
            view.num_channels = ReadLe16(fmt + 2);
            view.sample_rate = ReadLe32(fmt + 4);
            view.bits_per_sample = ReadLe16(fmt + 14);
            found_fmt = true;
        } else if (memcmp(chunk, "data", 4) == 0) {
            view.data = wav + payload_offset;
            view.data_size = chunk_size;
            found_data = true;
        }
        offset = next_offset;
    }

    if (!found_fmt || !found_data) {
        return ESP_ERR_NOT_FOUND;
    }
    if (view.audio_format != 1) {
        ESP_LOGW(TAG, "unsupported wav format=%u", static_cast<unsigned>(view.audio_format));
        return ESP_ERR_NOT_SUPPORTED;
    }
    if ((view.bits_per_sample != 8 && view.bits_per_sample != 16) ||
        (view.num_channels != 1 && view.num_channels != 2) ||
        view.sample_rate == 0) {
        ESP_LOGW(TAG, "unsupported wav params ch=%u rate=%u bits=%u",
                 static_cast<unsigned>(view.num_channels),
                 static_cast<unsigned>(view.sample_rate),
                 static_cast<unsigned>(view.bits_per_sample));
        return ESP_ERR_NOT_SUPPORTED;
    }
    *out = view;
    return ESP_OK;
}

int16_t ReadInputSample(const WavPcmView &view, size_t frame_index, uint16_t channel_index) {
    const size_t bytes_per_sample = view.bits_per_sample / 8;
    const size_t frame_size = bytes_per_sample * view.num_channels;
    const uint8_t *p = view.data + frame_index * frame_size + channel_index * bytes_per_sample;
    if (view.bits_per_sample == 16) {
        return static_cast<int16_t>(ReadLe16(p));
    }
    return static_cast<int16_t>(((int)p[0] - 128) << 8);
}

int16_t MixMonoSample(const WavPcmView &view, size_t frame_index) {
    if (view.num_channels == 1) {
        return ReadInputSample(view, frame_index, 0);
    }
    const int32_t left = ReadInputSample(view, frame_index, 0);
    const int32_t right = ReadInputSample(view, frame_index, 1);
    return static_cast<int16_t>((left + right) / 2);
}

}  // namespace

esp_err_t speaker_init(void) {
    if (s_tx_chan) return ESP_OK;

    i2s_chan_config_t chan_cfg = I2S_CHANNEL_DEFAULT_CONFIG(I2S_NUM_1, I2S_ROLE_MASTER);
    ESP_ERROR_CHECK(i2s_new_channel(&chan_cfg, &s_tx_chan, nullptr));

    i2s_std_config_t std_cfg = {};
    std_cfg.clk_cfg = I2S_STD_CLK_DEFAULT_CONFIG(SPK_SAMPLE_RATE);
    std_cfg.slot_cfg = I2S_STD_PHILIPS_SLOT_DEFAULT_CONFIG(I2S_DATA_BIT_WIDTH_16BIT,
                                                           I2S_SLOT_MODE_MONO);
    std_cfg.gpio_cfg.mclk = I2S_GPIO_UNUSED;
    std_cfg.gpio_cfg.bclk = (gpio_num_t)PIN_SPK_I2S_BCLK;
    std_cfg.gpio_cfg.ws   = (gpio_num_t)PIN_SPK_I2S_LRC;
    std_cfg.gpio_cfg.dout = (gpio_num_t)PIN_SPK_I2S_DOUT;
    std_cfg.gpio_cfg.din  = I2S_GPIO_UNUSED;

    ESP_ERROR_CHECK(i2s_channel_init_std_mode(s_tx_chan, &std_cfg));
    ESP_ERROR_CHECK(i2s_channel_enable(s_tx_chan));
    s_tx_enabled = true;

    ESP_LOGI(TAG, "speaker initialized: %dHz mono 16-bit", SPK_SAMPLE_RATE);
    return ESP_OK;
}

esp_err_t speaker_write(const void *data, size_t bytes,
                        size_t *out_written, uint32_t timeout_ms) {
    if (!s_tx_chan) return ESP_ERR_INVALID_STATE;
    if (!data || !bytes) return ESP_ERR_INVALID_ARG;
    if (!s_tx_enabled) {
        esp_err_t err = i2s_channel_enable(s_tx_chan);
        if (err != ESP_OK) return err;
        s_tx_enabled = true;
    }
    return i2s_channel_write(s_tx_chan, data, bytes, out_written,
                             pdMS_TO_TICKS(timeout_ms));
}

esp_err_t speaker_play_wav(const void *wav_data, size_t wav_size) {
    if (!s_tx_chan) return ESP_ERR_INVALID_STATE;
    WavPcmView view{};
    esp_err_t err = ParsePcmWav(static_cast<const uint8_t *>(wav_data), wav_size, &view);
    if (err != ESP_OK) {
        return err;
    }

    const size_t bytes_per_sample = view.bits_per_sample / 8;
    const size_t input_frame_size = bytes_per_sample * view.num_channels;
    const size_t input_frames = view.data_size / input_frame_size;
    if (input_frames == 0) {
        return ESP_ERR_INVALID_SIZE;
    }

    ESP_LOGI(TAG, "play wav src=%uHz ch=%u bits=%u duration_ms=%u",
             static_cast<unsigned>(view.sample_rate),
             static_cast<unsigned>(view.num_channels),
             static_cast<unsigned>(view.bits_per_sample),
             static_cast<unsigned>((input_frames * 1000ULL) / view.sample_rate));

    static constexpr size_t kOutChunkSamples = 320;
    int16_t out_buf[kOutChunkSamples];
    uint64_t src_pos_fp = 0;
    const uint64_t src_step_fp =
        (static_cast<uint64_t>(view.sample_rate) << 32) / SPK_SAMPLE_RATE;

    while ((src_pos_fp >> 32) < input_frames) {
        size_t out_count = 0;
        while (out_count < kOutChunkSamples) {
            const size_t src_index = static_cast<size_t>(src_pos_fp >> 32);
            if (src_index >= input_frames) {
                break;
            }
            out_buf[out_count++] = MixMonoSample(view, src_index);
            src_pos_fp += src_step_fp;
        }
        if (out_count == 0) {
            break;
        }
        size_t written = 0;
        err = speaker_write(out_buf, out_count * sizeof(int16_t), &written, 1000);
        if (err != ESP_OK) {
            return err;
        }
    }

    return speaker_flush();
}

esp_err_t speaker_play_beep(void) {
    if (!s_tx_chan) return ESP_ERR_INVALID_STATE;

    const int kFreq = 880;
    const int kDurMs = 200;
    const int kSamples = SPK_SAMPLE_RATE * kDurMs / 1000;

    int16_t buf[256];
    int total = 0;
    while (total < kSamples) {
        int n = (kSamples - total) > (int)(sizeof(buf) / sizeof(buf[0]))
                  ? (int)(sizeof(buf) / sizeof(buf[0]))
                  : (kSamples - total);
        for (int i = 0; i < n; ++i) {
            float t = (float)(total + i) / SPK_SAMPLE_RATE;
            float s = sinf(2.0f * (float)M_PI * kFreq * t);
            buf[i] = (int16_t)(s * 0.3f * 32767.0f);   // 30% volume
        }
        size_t written = 0;
        esp_err_t err = speaker_write(buf, n * sizeof(int16_t), &written, 1000);
        if (err != ESP_OK) return err;
        total += n;
    }

    return speaker_flush();
}

esp_err_t speaker_flush(void) {
    if (!s_tx_chan) {
        return ESP_ERR_INVALID_STATE;
    }
    if (!s_tx_enabled) {
        return ESP_OK;
    }
    int16_t buf[256] = {};
    const int kSilentMs = 100;
    int silent_samples = SPK_SAMPLE_RATE * kSilentMs / 1000;
    while (silent_samples > 0) {
        const int n = std::min(silent_samples, static_cast<int>(sizeof(buf) / sizeof(buf[0])));
        size_t written = 0;
        speaker_write(buf, n * sizeof(int16_t), &written, 500);
        silent_samples -= n;
    }
    i2s_channel_disable(s_tx_chan);
    s_tx_enabled = false;
    return ESP_OK;
}

esp_err_t speaker_deinit(void) {
    if (!s_tx_chan) return ESP_OK;
    if (s_tx_enabled) {
        i2s_channel_disable(s_tx_chan);
        s_tx_enabled = false;
    }
    i2s_del_channel(s_tx_chan);
    s_tx_chan = nullptr;
    return ESP_OK;
}
