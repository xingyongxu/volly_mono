#pragma once

#include <cstddef>
#include <cstdint>
#include <functional>
#include <memory>
#include <vector>

#include "audio/opus_audio_encoder.h"
#include "esp_err.h"
#include "protocol/protocol.h"

namespace edge_volly {

class AudioUplinkPipeline {
public:
    explicit AudioUplinkPipeline(Protocol &protocol);
    ~AudioUplinkPipeline() = default;

    esp_err_t Start();
    void SetStreamingEnabled(bool enabled);
    bool IsStreamingEnabled() const;
    void SetWakeFeedCallback(std::function<void(const int16_t *samples, size_t count)> callback);

private:
    struct PcmFrame {
        uint32_t timestamp_ms = 0;
        uint16_t size = 0;
        uint8_t data[1920];
    };

    static constexpr size_t kPcmQueueLength = 6;
    static constexpr uint32_t kMicReadTimeoutMs = 50;
    static constexpr size_t kMicChunkSamples = 160;
    static constexpr size_t kMicChunkBytes = kMicChunkSamples * sizeof(int16_t);
    static constexpr size_t kPcmFrameSamples = 960;

    static void MicCaptureTask(void *arg);
    static void AudioEncoderTask(void *arg);

    void RunMicCapture();
    void RunAudioEncoder();
    bool StreamingActive() const;

    Protocol &protocol_;
    OpusAudioEncoder encoder_;
    std::vector<int16_t> pcm_aligned_;
    std::function<void(const int16_t *samples, size_t count)> wake_feed_callback_;
    void *pcm_queue_ = nullptr;
    void *mic_task_handle_ = nullptr;
    void *encoder_task_handle_ = nullptr;
    bool streaming_enabled_ = false;
};

}  // namespace edge_volly
