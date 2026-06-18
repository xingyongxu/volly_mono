#include "audio/speaker_output.h"

#include <algorithm>
#include <cmath>
#include <cstdlib>
#include <cstring>
#include <math.h>

#include "audio/speaker.h"
#include "esp_log.h"
#include "freertos/FreeRTOS.h"
#include "freertos/queue.h"
#include "freertos/semphr.h"
#include "freertos/task.h"

namespace edge_volly {

static const char *TAG = "speaker_output";

esp_err_t SpeakerOutput::Start() {
    if (cmd_queue_ != nullptr) {
        return ESP_OK;  // already started
    }

    QueueHandle_t queue = xQueueCreate(kCmdQueueLength, sizeof(Command));
    if (queue == nullptr) {
        ESP_LOGE(TAG, "failed to create command queue");
        return ESP_ERR_NO_MEM;
    }
    cmd_queue_ = queue;

    TaskHandle_t task = nullptr;
    if (xTaskCreate(&SpeakerOutput::OutputTask, "audio_output",
                    kTaskStack, this, tskIDLE_PRIORITY + 6, &task) != pdPASS) {
        ESP_LOGE(TAG, "failed to create output task");
        vQueueDelete(queue);
        cmd_queue_ = nullptr;
        return ESP_ERR_NO_MEM;
    }
    task_handle_ = task;

    ESP_LOGI(TAG, "speaker output started queue=%u stack=%u",
             static_cast<unsigned>(kCmdQueueLength),
             static_cast<unsigned>(kTaskStack));
    return ESP_OK;
}

void SpeakerOutput::SetStreamFinishedCallback(StreamFinishedCallback cb) {
    stream_finished_cb_ = std::move(cb);
}

bool SpeakerOutput::WritePcm(const void *data, size_t bytes) {
    if (cmd_queue_ == nullptr || data == nullptr || bytes == 0) {
        return false;
    }

    uint8_t *buf = static_cast<uint8_t *>(malloc(bytes));
    if (buf == nullptr) {
        return false;
    }
    std::memcpy(buf, data, bytes);

    Command cmd{};
    cmd.type = CmdType::kPcmChunk;
    cmd.data = buf;
    cmd.size = static_cast<uint32_t>(bytes);
    cmd.done_sem = nullptr;
    cmd.result = nullptr;

    QueueHandle_t queue = static_cast<QueueHandle_t>(cmd_queue_);
    if (xQueueSend(queue, &cmd, portMAX_DELAY) != pdTRUE) {
        free(buf);
        return false;
    }
    return true;
}

void SpeakerOutput::EndStream() {
    if (cmd_queue_ == nullptr) return;

    Command cmd{};
    cmd.type = CmdType::kEndStream;
    cmd.data = nullptr;
    cmd.size = 0;
    cmd.done_sem = nullptr;
    cmd.result = nullptr;

    QueueHandle_t queue = static_cast<QueueHandle_t>(cmd_queue_);
    // Must succeed: drop oldest PCM if full
    if (uxQueueSpacesAvailable(queue) == 0) {
        Command dropped{};
        if (xQueueReceive(queue, &dropped, 0) == pdTRUE) {
            free(dropped.data);
        }
    }
    xQueueSend(queue, &cmd, 0);
}

void SpeakerOutput::AbortStream() {
    if (cmd_queue_ == nullptr) return;

    Command cmd{};
    cmd.type = CmdType::kAbortStream;
    cmd.data = nullptr;
    cmd.size = 0;
    cmd.done_sem = nullptr;
    cmd.result = nullptr;

    QueueHandle_t queue = static_cast<QueueHandle_t>(cmd_queue_);
    // Drop all pending PCM to ensure abort is processed quickly
    DrainPcm();
    if (uxQueueSpacesAvailable(queue) == 0) {
        Command dropped{};
        if (xQueueReceive(queue, &dropped, 0) == pdTRUE) {
            free(dropped.data);
        }
    }
    xQueueSend(queue, &cmd, 0);
}

esp_err_t SpeakerOutput::SubmitBlocking(CmdType type, const void *data, size_t size) {
    if (cmd_queue_ == nullptr) return ESP_ERR_INVALID_STATE;

    SemaphoreHandle_t sem = xSemaphoreCreateBinary();
    if (sem == nullptr) return ESP_ERR_NO_MEM;

    esp_err_t result = ESP_FAIL;

    Command cmd{};
    cmd.type = type;
    cmd.data = const_cast<uint8_t *>(static_cast<const uint8_t *>(data));
    cmd.size = static_cast<uint32_t>(size);
    cmd.done_sem = sem;
    cmd.result = &result;

    QueueHandle_t queue = static_cast<QueueHandle_t>(cmd_queue_);
    if (xQueueSend(queue, &cmd, pdMS_TO_TICKS(5000)) != pdTRUE) {
        vSemaphoreDelete(sem);
        return ESP_ERR_TIMEOUT;
    }

    // Wait for output task to finish executing the command
    xSemaphoreTake(sem, portMAX_DELAY);
    vSemaphoreDelete(sem);
    return result;
}

esp_err_t SpeakerOutput::PlayBeep() {
    return SubmitBlocking(CmdType::kPlayBeep);
}

esp_err_t SpeakerOutput::PlayWav(const void *wav_data, size_t wav_size) {
    return SubmitBlocking(CmdType::kPlayWav, wav_data, wav_size);
}

esp_err_t SpeakerOutput::Flush() {
    return SubmitBlocking(CmdType::kFlush);
}

void SpeakerOutput::DrainPcm() {
    QueueHandle_t queue = static_cast<QueueHandle_t>(cmd_queue_);
    if (queue == nullptr) return;

    // Drain only PCM chunks; re-enqueue non-PCM commands
    // Simple approach: drain everything, re-enqueue non-PCM
    Command cmds[kCmdQueueLength];
    size_t kept = 0;
    Command tmp{};
    while (xQueueReceive(queue, &tmp, 0) == pdTRUE) {
        if (tmp.type == CmdType::kPcmChunk) {
            free(tmp.data);
        } else {
            cmds[kept++] = tmp;
        }
    }
    for (size_t i = 0; i < kept; ++i) {
        xQueueSend(queue, &cmds[i], 0);
    }
}

void SpeakerOutput::OutputTask(void *arg) {
    auto *self = static_cast<SpeakerOutput *>(arg);
    self->Run();
}

void SpeakerOutput::Run() {
    Command cmd{};
    ESP_LOGI(TAG, "output task running");

    while (true) {
        if (xQueueReceive(static_cast<QueueHandle_t>(cmd_queue_), &cmd,
                          portMAX_DELAY) != pdTRUE) {
            continue;
        }

        switch (cmd.type) {
            case CmdType::kPcmChunk: {
                size_t written = 0;
                speaker_write(cmd.data, cmd.size, &written, 500);
                free(cmd.data);
                break;
            }

            case CmdType::kEndStream: {
                // All preceding PCM has been played (queue is FIFO).
                // Flush and fire callback.
                streaming_active_.store(false);
                DoFlush();
                ESP_LOGI(TAG, "stream ended (EOS)");
                if (stream_finished_cb_) {
                    stream_finished_cb_();
                }
                break;
            }

            case CmdType::kAbortStream: {
                streaming_active_.store(false);
                DoFlush();
                ESP_LOGI(TAG, "stream aborted");
                // No callback
                break;
            }

            case CmdType::kPlayBeep: {
                DoPlayBeep();
                if (cmd.done_sem) {
                    if (cmd.result) *cmd.result = ESP_OK;
                    xSemaphoreGive(static_cast<SemaphoreHandle_t>(cmd.done_sem));
                }
                break;
            }

            case CmdType::kPlayWav: {
                DoPlayWav(cmd.data, cmd.size);
                if (cmd.done_sem) {
                    if (cmd.result) *cmd.result = ESP_OK;
                    xSemaphoreGive(static_cast<SemaphoreHandle_t>(cmd.done_sem));
                }
                break;
            }

            case CmdType::kFlush: {
                DoFlush();
                if (cmd.done_sem) {
                    if (cmd.result) *cmd.result = ESP_OK;
                    xSemaphoreGive(static_cast<SemaphoreHandle_t>(cmd.done_sem));
                }
                break;
            }
        }
    }
}

void SpeakerOutput::DoFlush() {
    speaker_flush();
}

void SpeakerOutput::DoPlayBeep() {
    // Generate 880Hz sine tone, 200ms, 30% volume
    static constexpr int kFreq = 880;
    static constexpr int kDurMs = 200;
    static constexpr int kSamples = SPK_SAMPLE_RATE * kDurMs / 1000;

    int16_t buf[256];
    int total = 0;
    while (total < kSamples) {
        int n = std::min(kSamples - total, static_cast<int>(sizeof(buf) / sizeof(buf[0])));
        for (int i = 0; i < n; ++i) {
            float t = static_cast<float>(total + i) / SPK_SAMPLE_RATE;
            float s = sinf(2.0f * static_cast<float>(M_PI) * kFreq * t);
            buf[i] = static_cast<int16_t>(s * 0.3f * 32767.0f);
        }
        size_t written = 0;
        speaker_write(buf, n * sizeof(int16_t), &written, 1000);
        total += n;
    }
    DoFlush();
}

void SpeakerOutput::DoPlayWav(const uint8_t *data, size_t size) {
    // Delegate to the existing speaker_play_wav which handles parsing + resampling.
    // This is safe because we're the only thread calling speaker_write now.
    speaker_play_wav(data, size);
    // speaker_play_wav already calls speaker_flush() internally
}

}  // namespace edge_volly
