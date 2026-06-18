// Example: load MultiNet model based on NVS config.
//
// This file is intentionally "example-only":
// - If ESP-SR headers are available, it compiles into a working helper.
// - If not, it compiles into a stub returning ESP_ERR_NOT_SUPPORTED.
//
// Intended usage:
// - Call LoadWakeConfigFromNvs() to get language + candidate id.
// - Lookup candidate phrase from catalog.
// - Initialize ESP-SR model list from SPIFFS partition ("model").
// - Select multinet model by language and register *only one* command phrase.
#pragma once

#include "audio/wake_config.h"
#include "esp_err.h"

namespace edge_volly {

struct MultiNetHandle {
    // Owned by ESP-SR. Call DeinitMultiNet() to release.
    void *models = nullptr;          // srmodel_list_t*
    void *mn_iface = nullptr;        // esp_mn_iface_t*
    void *mn_data = nullptr;         // model data handle
    const char *mn_name = nullptr;   // selected model name (owned by models)
};

// Load model + configure speech commands for wake word.
// - duration_ms/threshold are knobs; sane defaults are provided by the caller.
esp_err_t InitMultiNetFromWakeConfig(const WakeConfig &cfg,
                                    int duration_ms,
                                    float threshold,
                                    MultiNetHandle *out);

void DeinitMultiNet(MultiNetHandle *handle);

}  // namespace edge_volly

