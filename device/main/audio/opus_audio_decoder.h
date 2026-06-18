#pragma once

#include <cstddef>
#include <cstdint>
#include <vector>

#include "esp_err.h"

namespace edge_volly {

class OpusAudioDecoder {
public:
    OpusAudioDecoder() = default;
    ~OpusAudioDecoder();

    esp_err_t Init();
    void Deinit();
    bool IsReady() const;

    // Decode one raw Opus frame into PCM s16 LE output.
    // |opus_data| must contain exactly one Opus frame.
    // Returns ESP_OK on success; pcm_out is resized to actual decoded bytes.
    esp_err_t Decode(const uint8_t *opus_data, size_t opus_len,
                     std::vector<uint8_t> *pcm_out);

    void Reset();

private:
    void *handle_ = nullptr;
    // 60ms @ 16kHz mono 16-bit = 960 samples * 2 bytes = 1920 bytes
    static constexpr size_t kPcmBufferBytes = 1920;
};

}  // namespace edge_volly
