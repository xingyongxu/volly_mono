#include "audio/audio_uplink_pipeline.h"

#include <cstring>

#include "audio/mic.h"
#include "esp_log.h"
#include "esp_timer.h"
#include "freertos/FreeRTOS.h"
#include "freertos/queue.h"
#include "freertos/task.h"

namespace edge_volly {

static const char *TAG = "audio_uplink";

AudioUplinkPipeline::AudioUplinkPipeline(Protocol &protocol) : protocol_(protocol) {
    pcm_aligned_.resize(kPcmFrameSamples);
}

esp_err_t AudioUplinkPipeline::Start() {
    esp_err_t err = encoder_.Init();
    if (err != ESP_OK) {
        return err;
    }
    if (encoder_.PcmFrameBytes() > sizeof(PcmFrame::data)) {
        ESP_LOGE(TAG, "pcm frame buffer too small: %u", static_cast<unsigned>(encoder_.PcmFrameBytes()));
        return ESP_ERR_INVALID_SIZE;
    }
    if ((encoder_.PcmFrameBytes() % kMicChunkBytes) != 0) {
        ESP_LOGE(TAG, "pcm frame bytes %u not divisible by mic chunk %u",
                 static_cast<unsigned>(encoder_.PcmFrameBytes()),
                 static_cast<unsigned>(kMicChunkBytes));
        return ESP_ERR_INVALID_SIZE;
    }

    if (pcm_queue_ == nullptr) {
        QueueHandle_t queue = xQueueCreate(kPcmQueueLength, sizeof(PcmFrame));
        if (queue == nullptr) {
            return ESP_ERR_NO_MEM;
        }
        pcm_queue_ = queue;
        ESP_LOGI(TAG, "pcm queue created handle=%p item=%u len=%u",
                 pcm_queue_, static_cast<unsigned>(sizeof(PcmFrame)),
                 static_cast<unsigned>(kPcmQueueLength));
    }
    if (mic_task_handle_ == nullptr) {
        TaskHandle_t task = nullptr;
        if (xTaskCreate(&AudioUplinkPipeline::MicCaptureTask, "mic_capture", 12288, this,
                        tskIDLE_PRIORITY + 2, &task) != pdPASS) {
            return ESP_ERR_NO_MEM;
        }
        mic_task_handle_ = task;
        ESP_LOGI(TAG, "mic task created handle=%p", mic_task_handle_);
    }
    if (encoder_task_handle_ == nullptr) {
        TaskHandle_t task = nullptr;
        if (xTaskCreate(&AudioUplinkPipeline::AudioEncoderTask, "audio_encoder", 24576, this,
                        tskIDLE_PRIORITY + 2, &task) != pdPASS) {
            return ESP_ERR_NO_MEM;
        }
        encoder_task_handle_ = task;
        ESP_LOGI(TAG, "encoder task created handle=%p", encoder_task_handle_);
    }
    ESP_LOGI(TAG, "audio uplink ready pcm_frame=%u frame_ms=%u queue=%u",
             static_cast<unsigned>(encoder_.PcmFrameBytes()),
             static_cast<unsigned>(encoder_.FrameDurationMs()),
             static_cast<unsigned>(kPcmQueueLength));
    return ESP_OK;
}

void AudioUplinkPipeline::SetStreamingEnabled(bool enabled) {
    ESP_LOGI(TAG, "set streaming enabled=%d current=%d queue=%p mic_task=%p enc_task=%p",
             enabled ? 1 : 0, streaming_enabled_ ? 1 : 0,
             pcm_queue_, mic_task_handle_, encoder_task_handle_);
    if (streaming_enabled_ == enabled) {
        return;
    }
    streaming_enabled_ = enabled;
    if (pcm_queue_ != nullptr) {
        ESP_LOGI(TAG, "reset pcm queue handle=%p waiting=%u free=%u",
                 pcm_queue_,
                 static_cast<unsigned>(uxQueueMessagesWaiting(static_cast<QueueHandle_t>(pcm_queue_))),
                 static_cast<unsigned>(uxQueueSpacesAvailable(static_cast<QueueHandle_t>(pcm_queue_))));
        xQueueReset(static_cast<QueueHandle_t>(pcm_queue_));
        ESP_LOGI(TAG, "pcm queue reset done handle=%p waiting=%u free=%u",
                 pcm_queue_,
                 static_cast<unsigned>(uxQueueMessagesWaiting(static_cast<QueueHandle_t>(pcm_queue_))),
                 static_cast<unsigned>(uxQueueSpacesAvailable(static_cast<QueueHandle_t>(pcm_queue_))));
    }
    if (enabled) {
        ESP_LOGI(TAG, "uplink streaming enabled");
    } else {
        ESP_LOGI(TAG, "uplink streaming disabled");
    }
}

bool AudioUplinkPipeline::IsStreamingEnabled() const {
    return streaming_enabled_;
}

void AudioUplinkPipeline::SetWakeFeedCallback(std::function<void(const int16_t *samples, size_t count)> callback) {
    wake_feed_callback_ = std::move(callback);
}

void AudioUplinkPipeline::MicCaptureTask(void *arg) {
    auto *self = static_cast<AudioUplinkPipeline *>(arg);
    if (self == nullptr) {
        vTaskDelete(nullptr);
        return;
    }
    ESP_LOGI(TAG, "mic task entry self=%p stack_hw=%u",
             self, static_cast<unsigned>(uxTaskGetStackHighWaterMark(nullptr)));
    self->RunMicCapture();
}

void AudioUplinkPipeline::AudioEncoderTask(void *arg) {
    auto *self = static_cast<AudioUplinkPipeline *>(arg);
    if (self == nullptr) {
        vTaskDelete(nullptr);
        return;
    }
    ESP_LOGI(TAG, "encoder task entry self=%p stack_hw=%u",
             self, static_cast<unsigned>(uxTaskGetStackHighWaterMark(nullptr)));
    self->RunAudioEncoder();
}

void AudioUplinkPipeline::RunMicCapture() {
    const size_t frame_bytes = encoder_.PcmFrameBytes();
    PcmFrame frame{};
    int16_t chunk_pcm[kMicChunkSamples] = {};
    uint32_t capture_count = 0;
    uint32_t timeout_count = 0;
    size_t filled = 0;
    uint32_t frame_timestamp_ms = 0;
    ESP_LOGI(TAG, "mic_capture start stack_hw=%u frame=%u",
             static_cast<unsigned>(uxTaskGetStackHighWaterMark(nullptr)),
             static_cast<unsigned>(frame_bytes));
    while (true) {
        size_t chunk = 0;
        esp_err_t err = mic_read(chunk_pcm, kMicChunkBytes, &chunk, kMicReadTimeoutMs);
        if (err != ESP_OK) {
            ++timeout_count;
            if (timeout_count == 1 || (timeout_count % 200) == 0) {
                ESP_LOGD(TAG, "mic_read timeout: %s stack_hw=%u streaming=%d count=%u",
                         esp_err_to_name(err),
                         static_cast<unsigned>(uxTaskGetStackHighWaterMark(nullptr)),
                         StreamingActive() ? 1 : 0,
                         static_cast<unsigned>(timeout_count));
            }
            vTaskDelay(pdMS_TO_TICKS(10));
            continue;
        }
        if (chunk == 0) {
            continue;
        }
        if (wake_feed_callback_) {
            wake_feed_callback_(chunk_pcm, chunk / sizeof(int16_t));
        }
        if (!StreamingActive()) {
            filled = 0;
            frame_timestamp_ms = 0;
            continue;
        }
        if (filled == 0) {
            frame_timestamp_ms = static_cast<uint32_t>(esp_timer_get_time() / 1000ULL);
        }
        std::memcpy(frame.data + filled, chunk_pcm, chunk);
        filled += chunk;
        if (!StreamingActive() || filled < frame_bytes) {
            continue;
        }

        frame.timestamp_ms = frame_timestamp_ms;
        frame.size = static_cast<uint16_t>(frame_bytes);
        ++capture_count;
        timeout_count = 0;
        if (capture_count == 1 || (capture_count % 50) == 0) {
            ESP_LOGI(TAG, "pcm frame #%u bytes=%u ts=%u free=%u stack_hw=%u",
                     static_cast<unsigned>(capture_count),
                     static_cast<unsigned>(frame.size),
                     static_cast<unsigned>(frame.timestamp_ms),
                     static_cast<unsigned>(uxQueueSpacesAvailable(static_cast<QueueHandle_t>(pcm_queue_))),
                     static_cast<unsigned>(uxTaskGetStackHighWaterMark(nullptr)));
        }
        QueueHandle_t queue = static_cast<QueueHandle_t>(pcm_queue_);
        if (uxQueueSpacesAvailable(queue) == 0) {
            PcmFrame dropped{};
            xQueueReceive(queue, &dropped, 0);
            ESP_LOGW(TAG, "pcm queue full, dropping oldest frame");
        }
        xQueueSend(queue, &frame, 0);
        filled = 0;
        frame_timestamp_ms = 0;
    }
}

void AudioUplinkPipeline::RunAudioEncoder() {
    PcmFrame frame{};
    std::vector<uint8_t> encoded;
    uint32_t encoded_count = 0;
    ESP_LOGI(TAG, "audio_encoder start stack_hw=%u queue=%p",
             static_cast<unsigned>(uxTaskGetStackHighWaterMark(nullptr)),
             pcm_queue_);
    while (true) {
        if (!StreamingActive()) {
            vTaskDelay(pdMS_TO_TICKS(20));
            continue;
        }
        if (xQueueReceive(static_cast<QueueHandle_t>(pcm_queue_), &frame, pdMS_TO_TICKS(50)) != pdTRUE) {
            continue;
        }
        if (!StreamingActive() || frame.size != encoder_.PcmFrameBytes()) {
            continue;
        }
        if (encoded_count == 0) {
            ESP_LOGI(TAG, "audio_encoder pre-encode stack_hw=%u frame=%u",
                     static_cast<unsigned>(uxTaskGetStackHighWaterMark(nullptr)),
                     static_cast<unsigned>(frame.size));
        }
        std::memcpy(pcm_aligned_.data(), frame.data, frame.size);
        if (encoder_.Encode(pcm_aligned_.data(), frame.size, &encoded) != ESP_OK ||
            encoded.empty()) {
            continue;
        }
        ++encoded_count;

        auto packet = std::make_unique<AudioStreamPacket>();
        packet->codec = AudioCodecType::kOpus;
        packet->sample_rate = encoder_.SampleRate();
        packet->frame_duration_ms = encoder_.FrameDurationMs();
        packet->timestamp_ms = frame.timestamp_ms;
        packet->payload = encoded;
        if (!protocol_.SendAudio(std::move(packet))) {
            ESP_LOGW(TAG, "protocol send audio failed ts=%u bytes=%u",
                     static_cast<unsigned>(frame.timestamp_ms),
                     static_cast<unsigned>(encoded.size()));
        }
    }
}

bool AudioUplinkPipeline::StreamingActive() const {
    return streaming_enabled_ && protocol_.IsAudioChannelOpened();
}

}  // namespace edge_volly
