#include "audio/audio_downlink_pipeline.h"

#include <cstdlib>
#include <cstring>

#include "esp_log.h"
#include "freertos/FreeRTOS.h"
#include "freertos/queue.h"
#include "freertos/task.h"

namespace edge_volly {

static const char *TAG = "audio_downlink";

esp_err_t AudioDownlinkPipeline::Start(SpeakerOutput *speaker_output) {
    if (speaker_output == nullptr) {
        ESP_LOGE(TAG, "speaker_output is null");
        return ESP_ERR_INVALID_ARG;
    }
    speaker_output_ = speaker_output;

    // Wire SpeakerOutput's stream-finished callback to our PlaybackFinishedCallback
    speaker_output_->SetStreamFinishedCallback([this]() {
        if (playback_finished_cb_) {
            playback_finished_cb_();
        }
    });

    esp_err_t err = decoder_.Init();
    if (err != ESP_OK) {
        ESP_LOGE(TAG, "decoder init failed: %s", esp_err_to_name(err));
        return err;
    }

    if (opus_queue_ == nullptr) {
        QueueHandle_t queue = xQueueCreate(kOpusQueueLength, sizeof(OpusPacket));
        if (queue == nullptr) {
            ESP_LOGE(TAG, "failed to create opus queue");
            return ESP_ERR_NO_MEM;
        }
        opus_queue_ = queue;
        ESP_LOGI(TAG, "opus queue created len=%u item=%u",
                 static_cast<unsigned>(kOpusQueueLength),
                 static_cast<unsigned>(sizeof(OpusPacket)));
    }

    if (decoder_task_handle_ == nullptr) {
        TaskHandle_t task = nullptr;
        if (xTaskCreate(&AudioDownlinkPipeline::DecoderTask, "audio_decoder",
                        kDecoderTaskStack, this, tskIDLE_PRIORITY + 2, &task) != pdPASS) {
            ESP_LOGE(TAG, "failed to create decoder task");
            return ESP_ERR_NO_MEM;
        }
        decoder_task_handle_ = task;
        ESP_LOGI(TAG, "decoder task created handle=%p", decoder_task_handle_);
    }

    ESP_LOGI(TAG, "audio downlink ready queue=%u", static_cast<unsigned>(kOpusQueueLength));
    return ESP_OK;
}

void AudioDownlinkPipeline::DrainQueue() {
    QueueHandle_t queue = static_cast<QueueHandle_t>(opus_queue_);
    OpusPacket pkt{};
    int count = 0;
    int sentinel_count = 0;
    while (xQueueReceive(queue, &pkt, 0) == pdTRUE) {
        if (pkt.data == nullptr && (pkt.len == kEosSentinel || pkt.len == kFlushSentinel)) {
            ++sentinel_count;
        } else {
            free(pkt.data);
            ++count;
        }
    }
    if (count > 0 || sentinel_count > 0) {
        ESP_LOGI(TAG, "drained %d frames + %d sentinels", count, sentinel_count);
    }
}

void AudioDownlinkPipeline::SetPlaybackEnabled(bool enabled) {
    const bool old = playback_enabled_.exchange(enabled);
    if (old == enabled) {
        return;
    }
    ESP_LOGI(TAG, "playback enabled=%d", enabled ? 1 : 0);
}

void AudioDownlinkPipeline::SetPlaybackFinishedCallback(PlaybackFinishedCallback cb) {
    playback_finished_cb_ = std::move(cb);
}

void AudioDownlinkPipeline::EnqueueEndOfStream() {
    if (opus_queue_ == nullptr) {
        return;
    }
    OpusPacket sentinel{};
    sentinel.data = nullptr;
    sentinel.len = kEosSentinel;
    QueueHandle_t queue = static_cast<QueueHandle_t>(opus_queue_);
    if (uxQueueSpacesAvailable(queue) == 0) {
        OpusPacket dropped{};
        if (xQueueReceive(queue, &dropped, 0) == pdTRUE) {
            free(dropped.data);
            ESP_LOGW(TAG, "EOS: dropped oldest frame to make room for sentinel");
        }
    }
    xQueueSend(queue, &sentinel, 0);
    ESP_LOGI(TAG, "EOS sentinel enqueued");
}

void AudioDownlinkPipeline::StopAndDrain() {
    playback_enabled_.store(false);
    if (opus_queue_ != nullptr) {
        DrainQueue();
        // Enqueue flush-only sentinel so the decoder task signals AbortStream
        // (flushes speaker without firing PlaybackFinishedCallback).
        OpusPacket sentinel{};
        sentinel.data = nullptr;
        sentinel.len = kFlushSentinel;
        xQueueSend(static_cast<QueueHandle_t>(opus_queue_), &sentinel, 0);
    }
    ESP_LOGI(TAG, "playback stopped and drained, flush sentinel enqueued");
}

bool AudioDownlinkPipeline::IsPlaybackEnabled() const {
    return playback_enabled_.load();
}

void AudioDownlinkPipeline::FeedOpusFrame(const uint8_t *data, size_t len) {
    if (opus_queue_ == nullptr || data == nullptr || len == 0) {
        return;
    }

    uint8_t *buf = static_cast<uint8_t *>(malloc(len));
    if (buf == nullptr) {
        ESP_LOGW(TAG, "malloc failed for opus payload len=%u",
                 static_cast<unsigned>(len));
        return;
    }
    std::memcpy(buf, data, len);

    OpusPacket pkt{};
    pkt.data = buf;
    pkt.len = static_cast<uint32_t>(len);

    QueueHandle_t queue = static_cast<QueueHandle_t>(opus_queue_);
    if (uxQueueSpacesAvailable(queue) == 0) {
        OpusPacket dropped{};
        xQueueReceive(queue, &dropped, 0);
        free(dropped.data);
        ESP_LOGW(TAG, "opus queue full, dropped oldest frame");
    }
    xQueueSend(queue, &pkt, 0);

    static uint32_t s_feed_count = 0;
    ++s_feed_count;
    if (s_feed_count == 1 || (s_feed_count % 50) == 0) {
        ESP_LOGI(TAG, "feed #%u len=%u queue_free=%u",
                 static_cast<unsigned>(s_feed_count),
                 static_cast<unsigned>(len),
                 static_cast<unsigned>(uxQueueSpacesAvailable(queue)));
    }
}

void AudioDownlinkPipeline::DecoderTask(void *arg) {
    auto *self = static_cast<AudioDownlinkPipeline *>(arg);
    self->RunDecoder();
}

void AudioDownlinkPipeline::RunDecoder() {
    OpusPacket pkt{};
    std::vector<uint8_t> pcm_buf;
    uint32_t frame_count = 0;
    uint32_t play_count = 0;

    ESP_LOGI(TAG, "decoder task entry stack_hw=%u",
             static_cast<unsigned>(uxTaskGetStackHighWaterMark(nullptr)));

    while (true) {
        if (xQueueReceive(static_cast<QueueHandle_t>(opus_queue_), &pkt,
                          portMAX_DELAY) != pdTRUE) {
            continue;
        }

        if (pkt.data == nullptr || pkt.len == 0) {
            if (pkt.data == nullptr && pkt.len == kEosSentinel) {
                // Normal EOS: signal SpeakerOutput to flush and fire callback
                playback_enabled_.store(false);
                decoder_.Reset();
                if (speaker_output_) {
                    speaker_output_->EndStream();
                }
                ESP_LOGI(TAG, "EOS sentinel consumed, playback disabled, decoded=%u played=%u",
                         static_cast<unsigned>(frame_count),
                         static_cast<unsigned>(play_count));
                frame_count = 0;
                play_count = 0;
            } else if (pkt.data == nullptr && pkt.len == kFlushSentinel) {
                // Flush-only sentinel (from StopAndDrain): abort stream, no callback
                playback_enabled_.store(false);
                decoder_.Reset();
                if (speaker_output_) {
                    speaker_output_->AbortStream();
                }
                ESP_LOGI(TAG, "flush sentinel consumed, playback disabled, decoded=%u played=%u",
                         static_cast<unsigned>(frame_count),
                         static_cast<unsigned>(play_count));
                frame_count = 0;
                play_count = 0;
            } else {
                free(pkt.data);
            }
            continue;
        }

        ++frame_count;

        esp_err_t err = decoder_.Decode(pkt.data, pkt.len, &pcm_buf);
        free(pkt.data);
        pkt.data = nullptr;

        if (err != ESP_OK || pcm_buf.empty()) {
            ESP_LOGW(TAG, "decode error frame#%u opus_len=%u",
                     static_cast<unsigned>(frame_count),
                     static_cast<unsigned>(pkt.len));
            continue;
        }

        ++play_count;
        if (play_count <= 3 || (play_count % 50) == 0) {
            ESP_LOGI(TAG, "decoded #%u opus=%u pcm=%u stack_hw=%u",
                     static_cast<unsigned>(play_count),
                     static_cast<unsigned>(pkt.len),
                     static_cast<unsigned>(pcm_buf.size()),
                     static_cast<unsigned>(uxTaskGetStackHighWaterMark(nullptr)));
        }

        // Push PCM to SpeakerOutput (single output task does I2S write)
        if (speaker_output_) {
            if (!speaker_output_->WritePcm(pcm_buf.data(), pcm_buf.size())) {
                ESP_LOGW(TAG, "speaker output queue full, PCM dropped");
            }
        }
    }
}

}  // namespace edge_volly
