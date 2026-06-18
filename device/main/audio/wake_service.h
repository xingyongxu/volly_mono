#pragma once

#include <atomic>
#include <cstddef>
#include <cstdint>
#include <functional>
#include <string>
#include <vector>

#include "audio/wake_config.h"
#include "esp_err.h"
#include "esp_mn_iface.h"
#include "model_path.h"

namespace edge_volly {

class WakeService {
public:
    using WakeDetectedCallback = std::function<void(const std::string &)>;
    // Local command callback: (command_id, display_text).
    using LocalCommandCallback = std::function<void(int command_id, const std::string &)>;

    // Well-known local command IDs (returned via LocalCommandCallback).
    static constexpr int kCmdIdWake = 1;
    static constexpr int kCmdIdStop = 2;

    WakeService();
    ~WakeService();

    esp_err_t Start(const WakeConfig &config, WakeDetectedCallback callback);
    void SetLocalCommandCallback(LocalCommandCallback callback);
    void SetEnabled(bool enabled);
    bool IsEnabled() const;
    bool IsReady() const;
    void FeedPcm(const int16_t *samples, size_t count);
    const std::string &ActiveWakePhrase() const;

private:
    struct WakeChunk {
        uint16_t sample_count = 0;
        int16_t data[160];
    };

    static constexpr size_t kWakeQueueLength = 12;
    static constexpr size_t kWakeTaskStack = 12288;
    static constexpr char kStorageBasePath[] = "/storage";
    static constexpr char kSrModelsFile[] = "/storage/srmodels.bin";

    static void WakeTask(void *arg);

    esp_err_t EnsureStorageMounted();
    esp_err_t LoadModelsFromStorage();
    esp_err_t InitMultiNet(const WakeConfig &config);
    esp_err_t ConfigurePhrase(const char *command_phrase, const char *display_text);
    void Cleanup();
    void Run();

    void *wake_queue_ = nullptr;
    void *wake_task_handle_ = nullptr;
    std::vector<uint8_t> srmodels_blob_;
    std::vector<int16_t> input_buffer_;
    srmodel_list_t *models_ = nullptr;
    esp_mn_iface_t *mn_iface_ = nullptr;
    model_iface_data_t *mn_data_ = nullptr;
    char *mn_name_ = nullptr;
    WakeDetectedCallback callback_;
    LocalCommandCallback local_command_callback_;
    std::string active_command_phrase_;
    std::string active_display_text_;
    std::atomic<bool> enabled_{false};
    std::atomic<bool> flush_requested_{false};
    bool storage_mounted_ = false;
};

}  // namespace edge_volly
