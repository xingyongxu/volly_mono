#include "audio/wake_config.h"

#include "esp_log.h"
#include "nvs.h"

namespace edge_volly {

namespace {

constexpr char kTag[] = "wake_config";
constexpr char kNamespace[] = "wake_cfg";
constexpr char kKeyLang[] = "lang";
constexpr char kKeyCandidateId[] = "id";

WakeLang ClampLang(uint8_t raw) {
    return (raw == static_cast<uint8_t>(WakeLang::kEn)) ? WakeLang::kEn : WakeLang::kZh;
}

}  // namespace

esp_err_t LoadWakeConfigFromNvs(WakeConfig *out) {
    if (out == nullptr) {
        return ESP_ERR_INVALID_ARG;
    }

    // Defaults.
    out->lang = WakeLang::kZh;
    out->candidate_id = PreferredWakeCandidateId(out->lang);

    nvs_handle_t handle = 0;
    esp_err_t err = nvs_open(kNamespace, NVS_READONLY, &handle);
    if (err == ESP_ERR_NVS_NOT_FOUND) {
        ESP_LOGI(kTag, "NVS config not found, using preferred default lang=zh id=%u",
                 static_cast<unsigned>(out->candidate_id));
        return ESP_OK;
    }
    if (err != ESP_OK) {
        ESP_LOGW(kTag, "nvs_open(read) failed: %s", esp_err_to_name(err));
        return err;
    }

    uint8_t lang_u8 = static_cast<uint8_t>(out->lang);
    err = nvs_get_u8(handle, kKeyLang, &lang_u8);
    if (err == ESP_OK) {
        out->lang = ClampLang(lang_u8);
        out->candidate_id = PreferredWakeCandidateId(out->lang);
    } else if (err != ESP_ERR_NVS_NOT_FOUND) {
        nvs_close(handle);
        return err;
    }

    uint16_t candidate_id = out->candidate_id;
    err = nvs_get_u16(handle, kKeyCandidateId, &candidate_id);
    nvs_close(handle);
    if (err == ESP_OK) {
        // Validate against catalog; otherwise fallback to default.
        if (FindWakeCandidateById(out->lang, candidate_id) != nullptr) {
            out->candidate_id = candidate_id;
        }
        ESP_LOGI(kTag, "NVS load ok lang=%s id=%u",
                 out->lang == WakeLang::kEn ? "en" : "zh",
                 static_cast<unsigned>(out->candidate_id));
        return ESP_OK;
    }
    if (err == ESP_ERR_NVS_NOT_FOUND) {
        ESP_LOGI(kTag, "NVS id not found, using default lang=%s id=%u",
                 out->lang == WakeLang::kEn ? "en" : "zh",
                 static_cast<unsigned>(out->candidate_id));
        return ESP_OK;
    }
    ESP_LOGW(kTag, "nvs_get_u16(id) failed: %s", esp_err_to_name(err));
    return err;
}

esp_err_t SaveWakeConfigToNvs(const WakeConfig &config) {
    nvs_handle_t handle = 0;
    esp_err_t err = nvs_open(kNamespace, NVS_READWRITE, &handle);
    if (err != ESP_OK) {
        return err;
    }

    const uint8_t lang_u8 = static_cast<uint8_t>(config.lang);
    err = nvs_set_u8(handle, kKeyLang, lang_u8);
    if (err == ESP_OK) {
        err = nvs_set_u16(handle, kKeyCandidateId, config.candidate_id);
    }
    if (err == ESP_OK) {
        err = nvs_commit(handle);
    }
    nvs_close(handle);
    if (err == ESP_OK) {
        ESP_LOGI(kTag, "NVS save ok lang=%s id=%u",
                 config.lang == WakeLang::kEn ? "en" : "zh",
                 static_cast<unsigned>(config.candidate_id));
    } else {
        ESP_LOGW(kTag, "NVS save failed: %s", esp_err_to_name(err));
    }
    return err;
}

}  // namespace edge_volly
