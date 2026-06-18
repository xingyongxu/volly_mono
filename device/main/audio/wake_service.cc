#include "audio/wake_service.h"

#include <cstdio>
#include <cstring>
#include <type_traits>

#include "audio/wake_word_catalog.h"
#include "esp_log.h"
#include "esp_spiffs.h"
#include "freertos/FreeRTOS.h"
#include "freertos/queue.h"
#include "freertos/task.h"
#include "model_path.h"
#include "esp_mn_iface.h"
#include "esp_mn_models.h"
#include "esp_mn_speech_commands.h"

namespace edge_volly {

namespace {

static const char *TAG = "wake_service";
static constexpr float kWakeDetectThreshold = 0.35f;
// Local stop command: "停一下"
static constexpr const char *kStopPhrase = "ting yi xia";
static constexpr const char *kStopDisplay = "停一下";

template <typename F>
esp_err_t CallMaybeErr(F &&fn) {
    if constexpr (std::is_same_v<decltype(fn()), esp_err_t>) {
        return fn();
    } else {
        fn();
        return ESP_OK;
    }
}

const char *LangFilter(WakeLang lang) {
    return (lang == WakeLang::kEn) ? "en" : "cn";
}

}  // namespace

constexpr char WakeService::kStorageBasePath[];
constexpr char WakeService::kSrModelsFile[];

WakeService::WakeService() = default;

WakeService::~WakeService() {
    Cleanup();
}

void WakeService::SetLocalCommandCallback(LocalCommandCallback callback) {
    local_command_callback_ = std::move(callback);
}

esp_err_t WakeService::Start(const WakeConfig &config, WakeDetectedCallback callback) {
    callback_ = std::move(callback);
    esp_err_t err = EnsureStorageMounted();
    if (err != ESP_OK) {
        return err;
    }
    err = LoadModelsFromStorage();
    if (err != ESP_OK) {
        return err;
    }
    err = InitMultiNet(config);
    if (err != ESP_OK) {
        return err;
    }
    if (wake_queue_ == nullptr) {
        QueueHandle_t queue = xQueueCreate(kWakeQueueLength, sizeof(WakeChunk));
        if (queue == nullptr) {
            return ESP_ERR_NO_MEM;
        }
        wake_queue_ = queue;
    }
    if (wake_task_handle_ == nullptr) {
        TaskHandle_t task = nullptr;
        if (xTaskCreate(&WakeService::WakeTask, "wake_service", kWakeTaskStack, this,
                        tskIDLE_PRIORITY + 2, &task) != pdPASS) {
            return ESP_ERR_NO_MEM;
        }
        wake_task_handle_ = task;
    }
    enabled_.store(true);
    ESP_LOGI(TAG, "wake service ready command=%s display=%s model=%s queue=%p",
             active_command_phrase_.c_str(),
             active_display_text_.c_str(),
             mn_name_ != nullptr ? mn_name_ : "(null)",
             wake_queue_);
    return ESP_OK;
}

void WakeService::SetEnabled(bool enabled) {
    const bool old = enabled_.exchange(enabled);
    if (old == enabled) {
        return;
    }
    // Request Run() to clear state on its own thread (avoid cross-thread vector access).
    flush_requested_.store(true);
    if (wake_queue_ != nullptr) {
        xQueueReset(static_cast<QueueHandle_t>(wake_queue_));
        // Push a dummy chunk to wake Run() so it processes the flush.
        WakeChunk dummy{};
        dummy.sample_count = 0;
        xQueueSend(static_cast<QueueHandle_t>(wake_queue_), &dummy, 0);
    }
    ESP_LOGI(TAG, "wake detection enabled=%d phrase=%s",
             enabled ? 1 : 0, active_display_text_.empty() ? "(none)" : active_display_text_.c_str());
}

bool WakeService::IsEnabled() const {
    return enabled_.load();
}

bool WakeService::IsReady() const {
    return mn_data_ != nullptr;
}

void WakeService::FeedPcm(const int16_t *samples, size_t count) {
    if (!enabled_.load() || wake_queue_ == nullptr || samples == nullptr || count == 0) {
        return;
    }
    WakeChunk chunk{};
    chunk.sample_count = static_cast<uint16_t>(count > 160 ? 160 : count);
    std::memcpy(chunk.data, samples, chunk.sample_count * sizeof(int16_t));
    QueueHandle_t queue = static_cast<QueueHandle_t>(wake_queue_);
    if (uxQueueSpacesAvailable(queue) == 0) {
        WakeChunk dropped{};
        xQueueReceive(queue, &dropped, 0);
    }
    xQueueSend(queue, &chunk, 0);
}

const std::string &WakeService::ActiveWakePhrase() const {
    return active_display_text_;
}

void WakeService::WakeTask(void *arg) {
    auto *self = static_cast<WakeService *>(arg);
    self->Run();
}

esp_err_t WakeService::EnsureStorageMounted() {
    if (storage_mounted_) {
        return ESP_OK;
    }
    esp_vfs_spiffs_conf_t conf = {};
    conf.base_path = kStorageBasePath;
    conf.partition_label = "storage";
    conf.max_files = 4;
    conf.format_if_mount_failed = false;
    esp_err_t err = esp_vfs_spiffs_register(&conf);
    if (err == ESP_ERR_INVALID_STATE) {
        storage_mounted_ = true;
        return ESP_OK;
    }
    if (err != ESP_OK) {
        ESP_LOGE(TAG, "spiffs mount failed: %s", esp_err_to_name(err));
        return err;
    }
    storage_mounted_ = true;
    return ESP_OK;
}

esp_err_t WakeService::LoadModelsFromStorage() {
    if (models_ != nullptr) {
        return ESP_OK;
    }
    FILE *fp = std::fopen(kSrModelsFile, "rb");
    if (fp == nullptr) {
        ESP_LOGE(TAG, "failed to open %s", kSrModelsFile);
        return ESP_ERR_NOT_FOUND;
    }
    if (std::fseek(fp, 0, SEEK_END) != 0) {
        std::fclose(fp);
        return ESP_FAIL;
    }
    long size = std::ftell(fp);
    if (size <= 0) {
        std::fclose(fp);
        return ESP_ERR_INVALID_SIZE;
    }
    std::rewind(fp);
    srmodels_blob_.resize(static_cast<size_t>(size));
    if (std::fread(srmodels_blob_.data(), 1, srmodels_blob_.size(), fp) != srmodels_blob_.size()) {
        std::fclose(fp);
        srmodels_blob_.clear();
        return ESP_FAIL;
    }
    std::fclose(fp);

    models_ = srmodel_load(srmodels_blob_.data());
    if (models_ == nullptr || models_->num <= 0) {
        ESP_LOGE(TAG, "failed to load srmodels.bin");
        return ESP_ERR_INVALID_RESPONSE;
    }
    ESP_LOGI(TAG, "loaded srmodels.bin bytes=%u model_count=%d",
             static_cast<unsigned>(srmodels_blob_.size()), models_->num);
    return ESP_OK;
}

esp_err_t WakeService::InitMultiNet(const WakeConfig &config) {
    const WakeWordCandidate *candidate =
        FindWakeCandidateById(config.lang, config.candidate_id);
    if (candidate == nullptr) {
        candidate = FindWakeCandidateById(config.lang, DefaultWakeCandidateId(config.lang));
    }
    if (candidate == nullptr) {
        return ESP_ERR_INVALID_ARG;
    }

    mn_name_ = esp_srmodel_filter(models_, ESP_MN_PREFIX, LangFilter(config.lang));
    if (mn_name_ == nullptr) {
        mn_name_ = esp_srmodel_filter(models_, ESP_MN_PREFIX, nullptr);
    }
    if (mn_name_ == nullptr) {
        ESP_LOGE(TAG, "no multinet model available");
        return ESP_ERR_NOT_FOUND;
    }

    mn_iface_ = esp_mn_handle_from_name(mn_name_);
    if (mn_iface_ == nullptr) {
        return ESP_ERR_NOT_FOUND;
    }
    mn_data_ = mn_iface_->create(mn_name_, 3000);
    if (mn_data_ == nullptr) {
        return ESP_ERR_NO_MEM;
    }
    mn_iface_->set_det_threshold(mn_data_, kWakeDetectThreshold);

    esp_err_t err = ConfigurePhrase(candidate->phrase, candidate->display);
    if (err != ESP_OK && candidate->id != DefaultWakeCandidateId(config.lang)) {
        const auto *fallback = FindWakeCandidateById(config.lang, DefaultWakeCandidateId(config.lang));
        if (fallback != nullptr) {
            ESP_LOGW(TAG, "wake phrase unsupported: command=%s display=%s, fallback=%s",
                     candidate->phrase, candidate->display, fallback->display);
            err = ConfigurePhrase(fallback->phrase, fallback->display);
        }
    }
    if (err != ESP_OK) {
        mn_iface_->destroy(mn_data_);
        mn_data_ = nullptr;
        mn_iface_ = nullptr;
        return err;
    }
    return ESP_OK;
}

esp_err_t WakeService::ConfigurePhrase(const char *command_phrase, const char *display_text) {
    if (mn_data_ == nullptr || mn_iface_ == nullptr ||
        command_phrase == nullptr || command_phrase[0] == '\0' ||
        display_text == nullptr || display_text[0] == '\0') {
        return ESP_ERR_INVALID_ARG;
    }
    (void)CallMaybeErr([]() { return esp_mn_commands_clear(); });
    esp_err_t err = CallMaybeErr([&]() { return esp_mn_commands_add(kCmdIdWake, command_phrase); });
    if (err == ESP_OK) {
        // Register local stop command alongside the wake word.
        esp_err_t stop_err = CallMaybeErr([]() { return esp_mn_commands_add(kCmdIdStop, kStopPhrase); });
        if (stop_err != ESP_OK) {
            ESP_LOGW(TAG, "stop command rejected phrase=%s err=%s", kStopPhrase, esp_err_to_name(stop_err));
        }
        err = CallMaybeErr([]() { return esp_mn_commands_update(); });
    }
    if (err != ESP_OK) {
        ESP_LOGW(TAG, "wake phrase rejected command=%s display=%s err=%s",
                 command_phrase, display_text, esp_err_to_name(err));
        return err;
    }
    active_command_phrase_ = command_phrase;
    active_display_text_ = display_text;
    ESP_LOGI(TAG, "wake phrase configured command=%s display=%s threshold=%.2f",
             active_command_phrase_.c_str(),
             active_display_text_.c_str(),
             static_cast<double>(kWakeDetectThreshold));
    mn_iface_->print_active_speech_commands(mn_data_);
    return ESP_OK;
}

void WakeService::Cleanup() {
    enabled_.store(false);
    if (mn_data_ != nullptr && mn_iface_ != nullptr) {
        mn_iface_->destroy(mn_data_);
        mn_data_ = nullptr;
    }
    if (models_ != nullptr) {
        esp_srmodel_deinit(models_);
        models_ = nullptr;
    }
    srmodels_blob_.clear();
}

void WakeService::Run() {
    WakeChunk chunk{};
    uint32_t feed_count = 0;
    uint32_t detect_count = 0;
    uint32_t timeout_count = 0;
    int last_chunk_size = 0;
    ESP_LOGI(TAG, "wake task entry queue=%p stack_hw=%u",
             wake_queue_, static_cast<unsigned>(uxTaskGetStackHighWaterMark(nullptr)));
    while (true) {
        if (xQueueReceive(static_cast<QueueHandle_t>(wake_queue_), &chunk, portMAX_DELAY) != pdTRUE) {
            continue;
        }
        // Handle flush request from SetEnabled() (must run on this task's thread).
        if (flush_requested_.exchange(false)) {
            input_buffer_.clear();
            if (mn_data_ != nullptr && mn_iface_ != nullptr) {
                mn_iface_->clean(mn_data_);
            }
        }
        if (!enabled_.load() || mn_data_ == nullptr || mn_iface_ == nullptr || chunk.sample_count == 0) {
            continue;
        }
        input_buffer_.insert(input_buffer_.end(), chunk.data, chunk.data + chunk.sample_count);
        const int chunk_size = mn_iface_->get_samp_chunksize(mn_data_);
        if (last_chunk_size == 0 && chunk_size > 0) {
            last_chunk_size = chunk_size;
            ESP_LOGI(TAG, "wake detector chunk_size=%d sample_count=%u",
                     chunk_size, static_cast<unsigned>(chunk.sample_count));
        }
        while (chunk_size > 0 && input_buffer_.size() >= static_cast<size_t>(chunk_size)) {
            ++feed_count;
            esp_mn_state_t state = mn_iface_->detect(mn_data_, input_buffer_.data());
            // Yield after each inference to avoid starving IDLE task (watchdog).
            taskYIELD();
            if (state == ESP_MN_STATE_DETECTED) {
                ++detect_count;
                esp_mn_results_t *result = mn_iface_->get_results(mn_data_);
                int cmd_id = (result != nullptr && result->num > 0) ? result->command_id[0] : -1;
                float prob = (result != nullptr && result->num > 0) ? result->prob[0] : 0.0f;
                ESP_LOGI(TAG, "detected cmd_id=%d prob=%.3f command=%s stack_hw=%u",
                         cmd_id, prob,
                         active_command_phrase_.c_str(),
                         static_cast<unsigned>(uxTaskGetStackHighWaterMark(nullptr)));
                input_buffer_.clear();
                mn_iface_->clean(mn_data_);

                if (cmd_id == kCmdIdStop) {
                    // Local stop command — notify application, keep wake enabled.
                    ESP_LOGI(TAG, "local stop detected display=%s", kStopDisplay);
                    if (local_command_callback_) {
                        local_command_callback_(kCmdIdStop, kStopDisplay);
                    }
                } else {
                    // Wake word detected — disable wake and notify application.
                    enabled_.store(false);
                    if (callback_) {
                        callback_(active_display_text_);
                    }
                }
                break;
            }
            if (state == ESP_MN_STATE_TIMEOUT) {
                ++timeout_count;
                if (timeout_count == 1 || (timeout_count % 20) == 0) {
                    ESP_LOGI(TAG, "wake timeout count=%u feed=%u queue_free=%u stack_hw=%u",
                             static_cast<unsigned>(timeout_count),
                             static_cast<unsigned>(feed_count),
                             static_cast<unsigned>(uxQueueSpacesAvailable(static_cast<QueueHandle_t>(wake_queue_))),
                             static_cast<unsigned>(uxTaskGetStackHighWaterMark(nullptr)));
                }
                mn_iface_->clean(mn_data_);
            }
            if (feed_count == 1 || (feed_count % 100) == 0) {
                ESP_LOGI(TAG, "wake alive feed=%u timeout=%u buffered=%u queue_free=%u",
                         static_cast<unsigned>(feed_count),
                         static_cast<unsigned>(timeout_count),
                         static_cast<unsigned>(input_buffer_.size()),
                         static_cast<unsigned>(uxQueueSpacesAvailable(static_cast<QueueHandle_t>(wake_queue_))));
            }
            input_buffer_.erase(input_buffer_.begin(), input_buffer_.begin() + chunk_size);
        }
    }
}

}  // namespace edge_volly
