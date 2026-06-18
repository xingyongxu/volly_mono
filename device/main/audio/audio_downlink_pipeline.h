#pragma once

#include <atomic>
#include <cstddef>
#include <cstdint>
#include <functional>

#include "audio/opus_audio_decoder.h"
#include "audio/speaker_output.h"
#include "esp_err.h"

namespace edge_volly {

class AudioDownlinkPipeline {
public:
    using PlaybackFinishedCallback = std::function<void()>;

    AudioDownlinkPipeline() = default;
    ~AudioDownlinkPipeline() = default;

    // Initialize decoder and start decoder task. speaker_output must already be started.
    esp_err_t Start(SpeakerOutput *speaker_output);

    // Enable/disable playback. When disabled, incoming frames are discarded.
    void SetPlaybackEnabled(bool enabled);
    bool IsPlaybackEnabled() const;

    // Hard stop: disable playback, discard all queued opus frames, abort speaker stream.
    void StopAndDrain();

    // Enqueue an end-of-stream sentinel. The decoder task will decode all
    // queued frames, then signal SpeakerOutput::EndStream() which flushes
    // and fires the PlaybackFinishedCallback.
    void EnqueueEndOfStream();

    // Called via SpeakerOutput when EOS is consumed.
    void SetPlaybackFinishedCallback(PlaybackFinishedCallback cb);

    // Feed an Opus payload from the protocol layer (called from protocol task).
    void FeedOpusFrame(const uint8_t *data, size_t len);

private:
    struct OpusPacket {
        uint8_t *data;   // heap-allocated, receiver must free()
        uint32_t len;
    };

    // Sentinel: data==nullptr && len==kEosSentinel → decode done, signal EndStream
    static constexpr uint32_t kEosSentinel = UINT32_MAX;
    // Flush-only sentinel: data==nullptr && len==kFlushSentinel → AbortStream, no callback
    static constexpr uint32_t kFlushSentinel = UINT32_MAX - 1;

    static constexpr size_t kOpusQueueLength = 500;
    static constexpr size_t kDecoderTaskStack = 12288;

    static void DecoderTask(void *arg);
    void RunDecoder();
    void DrainQueue();

    OpusAudioDecoder decoder_;
    SpeakerOutput *speaker_output_ = nullptr;
    void *opus_queue_ = nullptr;
    void *decoder_task_handle_ = nullptr;
    std::atomic<bool> playback_enabled_{false};
    PlaybackFinishedCallback playback_finished_cb_;
};

}  // namespace edge_volly
