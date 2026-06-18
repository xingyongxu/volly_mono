#include "board.h"
#include "pinout.h"

#include "driver/gpio.h"
#include "esp_log.h"
#include "esp_event.h"
#include "esp_netif.h"
#include "nvs_flash.h"

static const char *TAG = "board";

// ====== 编译期引脚冲突自检 (TR-2.1) ======
// 简单做法：把所有引脚号收集起来，用 C++17 constexpr 检测重复。
#include <array>
#include <algorithm>

static constexpr std::array<int, 10> kAllPins = {
    PIN_MIC_I2S_BCLK, PIN_MIC_I2S_WS,  PIN_MIC_I2S_DIN,
    PIN_SPK_I2S_BCLK, PIN_SPK_I2S_LRC, PIN_SPK_I2S_DOUT,
    PIN_OLED_SCL,     PIN_OLED_SDA,
    PIN_SERVO_1,      PIN_SERVO_2,
};

static constexpr bool has_no_duplicate_pins() {
    auto pins = kAllPins;
    for (size_t i = 0; i < pins.size(); ++i) {
        for (size_t j = i + 1; j < pins.size(); ++j) {
            if (pins[i] == pins[j]) return false;
        }
    }
    return true;
}

static_assert(has_no_duplicate_pins(),
              "GPIO pin conflict detected in pinout.h, please re-check assignments.");

esp_err_t board_system_init(void) {
    // 1. NVS（Wi-Fi 配网与参数存储）
    esp_err_t err = nvs_flash_init();
    if (err == ESP_ERR_NVS_NO_FREE_PAGES || err == ESP_ERR_NVS_NEW_VERSION_FOUND) {
        ESP_LOGW(TAG, "NVS partition needs erase, formatting...");
        ESP_ERROR_CHECK(nvs_flash_erase());
        err = nvs_flash_init();
    }
    ESP_ERROR_CHECK(err);

    // 2. 默认事件循环
    ESP_ERROR_CHECK(esp_event_loop_create_default());

    // 3. 网络接口栈（供 Wi-Fi 模块使用）
    ESP_ERROR_CHECK(esp_netif_init());

    ESP_LOGI(TAG, "board system initialized");
    return ESP_OK;
}
