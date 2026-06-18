#include "audio/wake_model_loader_example.h"

#include <cstring>
#include <type_traits>

#include "esp_log.h"

namespace edge_volly {

static const char *TAG = "wake_model";

// If the project hasn't added ESP-SR yet, keep build green.
#if __has_include("esp_srmodel.h") && __has_include("esp_mn_iface.h") && __has_include("esp_mn_speech_commands.h")

#include <esp_mn_iface.h>
#include <esp_mn_models.h>
#include <esp_mn_speech_commands.h>
#include <esp_srmodel.h>

namespace {

// esp-sr speech-command APIs have varied across versions (some return void, some return esp_err_t).
// Wrap them so we can always surface failures when available.
template <typename F>
esp_err_t CallMaybeErr(F &&fn) {
    if constexpr (std::is_same_v<decltype(fn()), esp_err_t>) {
        return fn();
    } else {
        fn();
        return ESP_OK;
    }
}

}  // namespace

static const char *LangToModelFilter(WakeLang lang) {
    // Matches xiaozhi style: "cn" / "en".
    return (lang == WakeLang::kEn) ? "en" : "cn";
}

esp_err_t InitMultiNetFromWakeConfig(const WakeConfig &cfg,
                                    int duration_ms,
                                    float threshold,
                                    MultiNetHandle *out) {
    if (out == nullptr) {
        return ESP_ERR_INVALID_ARG;
    }
    std::memset(out, 0, sizeof(*out));

    const WakeWordCandidate *candidate = FindWakeCandidateById(cfg.lang, cfg.candidate_id);
    if (candidate == nullptr || candidate->phrase == nullptr || candidate->phrase[0] == '\0') {
        ESP_LOGW(TAG, "invalid wake candidate lang=%u id=%u, falling back to default",
                 static_cast<unsigned>(cfg.lang),
                 static_cast<unsigned>(cfg.candidate_id));
        const uint16_t fallback_id = DefaultWakeCandidateId(cfg.lang);
        candidate = FindWakeCandidateById(cfg.lang, fallback_id);
        if (candidate == nullptr) {
            return ESP_ERR_INVALID_STATE;
        }
    }

    // Load srmodels.bin from SPIFFS partition named "model".
    // You must ensure the partition exists and contains the packed models.
    srmodel_list_t *models = esp_srmodel_init("model");
    if (models == nullptr || models->num <= 0) {
        ESP_LOGE(TAG, "esp_srmodel_init(\"model\") failed or empty");
        return ESP_ERR_NOT_FOUND;
    }

    const char *mn_name = esp_srmodel_filter(models, ESP_MN_PREFIX, LangToModelFilter(cfg.lang));
    if (mn_name == nullptr) {
        ESP_LOGW(TAG, "multinet language model not found, falling back to any multinet");
        mn_name = esp_srmodel_filter(models, ESP_MN_PREFIX, nullptr);
    }
    if (mn_name == nullptr) {
        esp_srmodel_deinit(models);
        ESP_LOGE(TAG, "no multinet model found in srmodels");
        return ESP_ERR_NOT_FOUND;
    }

    const esp_mn_iface_t *mn_iface = esp_mn_handle_from_name(mn_name);
    if (mn_iface == nullptr) {
        esp_srmodel_deinit(models);
        return ESP_ERR_NOT_FOUND;
    }

    void *mn_data = mn_iface->create(mn_name, duration_ms);
    if (mn_data == nullptr) {
        esp_srmodel_deinit(models);
        return ESP_ERR_NO_MEM;
    }
    mn_iface->set_det_threshold(mn_data, threshold);

    // Register only ONE command phrase to minimize false positives.
    // Command id starts from 1.
    (void)CallMaybeErr([]() { return esp_mn_commands_clear(); });
    esp_err_t cmd_err = CallMaybeErr([&]() { return esp_mn_commands_add(1, candidate->phrase); });
    if (cmd_err == ESP_OK) {
        cmd_err = CallMaybeErr([]() { return esp_mn_commands_update(); });
    }
    if (cmd_err != ESP_OK) {
        // Common failure mode: phrase is out-of-vocabulary for the selected MultiNet model.
        // Surface it as an error so callers can fallback to a default candidate and/or alert the user.
        ESP_LOGW(TAG, "multinet command setup failed lang=%s phrase=%s err=%s",
                 LangToModelFilter(cfg.lang), candidate->phrase, esp_err_to_name(cmd_err));
        mn_iface->destroy(mn_data);
        esp_srmodel_deinit(models);
        return cmd_err;
    }

    ESP_LOGI(TAG, "multinet ready lang=%s model=%s wake_phrase=%s thr=%.2f dur=%d",
             LangToModelFilter(cfg.lang), mn_name, candidate->phrase, threshold, duration_ms);

    out->models = models;
    out->mn_name = mn_name;
    out->mn_iface = const_cast<esp_mn_iface_t *>(mn_iface);
    out->mn_data = mn_data;
    return ESP_OK;
}

void DeinitMultiNet(MultiNetHandle *handle) {
    if (handle == nullptr) {
        return;
    }
    auto *mn_iface = static_cast<esp_mn_iface_t *>(handle->mn_iface);
    if (handle->mn_data != nullptr && mn_iface != nullptr) {
        mn_iface->destroy(handle->mn_data);
    }
    if (handle->models != nullptr) {
        esp_srmodel_deinit(static_cast<srmodel_list_t *>(handle->models));
    }
    std::memset(handle, 0, sizeof(*handle));
}

#else  // ESP-SR headers not available

esp_err_t InitMultiNetFromWakeConfig(const WakeConfig &,
                                    int,
                                    float,
                                    MultiNetHandle *out) {
    if (out != nullptr) {
        std::memset(out, 0, sizeof(*out));
    }
    ESP_LOGW(TAG, "ESP-SR not available: add espressif/esp-sr component to enable wake word");
    return ESP_ERR_NOT_SUPPORTED;
}

void DeinitMultiNet(MultiNetHandle *handle) {
    if (handle != nullptr) {
        std::memset(handle, 0, sizeof(*handle));
    }
}

#endif

}  // namespace edge_volly
