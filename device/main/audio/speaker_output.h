#pragma once

#include <atomic>
#include <cstddef>
#include <cstdint>
#include <functional>

#include "esp_err.h"

namespace edge_volly {

// SpeakerOutput — single-task audio output scheduler.
// All I2S writes are serialized through one FreeRTOS task.
// Callers submit commands; blocking variants wait for completion.
class SpeakerOutput {
public:
    using StreamFinishedCallback = std::function<void()>;

    SpeakerOutput() = default;
    ~SpeakerOutput() = default;

    // Initialize and start the output task. Must be called once after speaker_init().
    esp_err_t Start();

    // --- Streaming interface (used by audio_decoder for TTS playback) ---

    // Submit a PCM chunk for playback. Blocks until queue has space (backpressure).
    // data is copied internally. Returns true if enqueued successfully.
    bool WritePcm(const void *data, size_t bytes);

    // Signal end-of-stream. After all queued PCM is played, fires the
    // StreamFinishedCallback and flushes the speaker.
    void EndStream();

    // Stop streaming immediately: discard all queued PCM, flush speaker.
    // Does NOT fire StreamFinishedCallback.
    void AbortStream();

    // Set callback fired when EndStream sentinel is consumed.
    void SetStreamFinishedCallback(StreamFinishedCallback cb);

    // --- One-shot interface (beep, wav, flush) ---
    // These block the caller until the output task finishes executing them.
    // If streaming is active, the one-shot waits until streaming ends.

    esp_err_t PlayBeep();
    esp_err_t PlayWav(const void *wav_data, size_t wav_size);
    esp_err_t Flush();

private:
    enum class CmdType : uint8_t {
        kPcmChunk,      // PCM data to write
        kEndStream,     // EOS sentinel (flush + callback)
        kAbortStream,   // stop + drain + flush (no callback)
        kPlayBeep,      // one-shot beep
        kPlayWav,       // one-shot wav
        kFlush,         // just flush
    };

    struct Command {
        CmdType type;
        uint8_t *data;      // heap-allocated PCM or wav pointer (caller-owned for wav)
        uint32_t size;
        void *done_sem;     // semaphore to signal completion (for blocking calls)
        esp_err_t *result;  // pointer to store result (for blocking calls)
    };

    static constexpr size_t kCmdQueueLength = 64;
    static constexpr size_t kTaskStack = 4096;

    static void OutputTask(void *arg);
    void Run();
    void DrainPcm();
    void DoFlush();
    void DoPlayBeep();
    void DoPlayWav(const uint8_t *data, size_t size);

    esp_err_t SubmitBlocking(CmdType type, const void *data = nullptr, size_t size = 0);

    void *cmd_queue_ = nullptr;
    void *task_handle_ = nullptr;
    StreamFinishedCallback stream_finished_cb_;
    std::atomic<bool> streaming_active_{false};
};

}  // namespace edge_volly
