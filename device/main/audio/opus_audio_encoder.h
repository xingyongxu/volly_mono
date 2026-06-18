#pragma once

#include <cstddef>
#include <cstdint>
#include <vector>

#include "esp_err.h"

namespace edge_volly {

class OpusAudioEncoder {
public:
    OpusAudioEncoder() = default;
    ~OpusAudioEncoder();

    esp_err_t Init();
    void Deinit();

    size_t PcmFrameBytes() const;
    int FrameDurationMs() const;
    int SampleRate() const;
    bool IsReady() const;

    esp_err_t Encode(const int16_t *pcm, size_t pcm_bytes, std::vector<uint8_t> *opus_out);

private:
    void *handle_ = nullptr;
    int input_frame_bytes_ = 0;
    int output_frame_bytes_ = 0;
};

}  // namespace edge_volly
