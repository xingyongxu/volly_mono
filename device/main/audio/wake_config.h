#pragma once

#include <cstdint>

#include "audio/wake_word_catalog.h"
#include "esp_err.h"

namespace edge_volly {

// Stored in NVS (plain, not encrypted).
struct WakeConfig {
    WakeLang lang = WakeLang::kZh;
    uint16_t candidate_id = 1;
};

// NVS namespace/keys are kept small and stable for OTA compatibility.
// - namespace: "wake_cfg"
// - key_u8:    "lang"   (0 = zh, 1 = en)
// - key_u16:   "id"     (candidate id)
esp_err_t LoadWakeConfigFromNvs(WakeConfig *out);

// Optional helper used by provisioning / mobile app settings page.
esp_err_t SaveWakeConfigToNvs(const WakeConfig &config);

}  // namespace edge_volly

