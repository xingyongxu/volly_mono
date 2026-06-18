#include "esp_log.h"

#include <memory>

#include "app/application.h"
#include "app/device_services.h"
#include "audio/mic.h"
#include "audio/speaker.h"
#include "board/board.h"
#include "control/mcp_server.h"
#include "display/display.h"
#include "network/network_manager.h"
#include "protocol/websocket_protocol.h"
#include "servo/servo.h"

static const char *TAG = "main";

extern "C" void app_main(void) {
    ESP_LOGI(TAG, "edge_volly stage-2 booting...");

    ESP_LOGI(TAG, "init: board_system_init");
    ESP_ERROR_CHECK(board_system_init());

    ESP_LOGI(TAG, "init: display_init");
    ESP_ERROR_CHECK(display_init());
    ESP_LOGI(TAG, "init: display_init done");

    ESP_LOGI(TAG, "init: speaker_init");
    ESP_ERROR_CHECK(speaker_init());
    ESP_LOGI(TAG, "init: speaker_init done");

    ESP_LOGI(TAG, "init: mic_init");
    ESP_ERROR_CHECK(mic_init());
    ESP_LOGI(TAG, "init: mic_init done");

    ESP_LOGI(TAG, "init: servo_init");
    ESP_ERROR_CHECK(servo_init());
    ESP_LOGI(TAG, "init: servo_init done");

    static edge_volly::LegacyStatusDisplay display;
    static edge_volly::LegacySpeaker speaker;
    static edge_volly::LegacyServoController servo;
    static edge_volly::WifiProvisioningNetworkManager network;
    static edge_volly::McpServer mcp_server;
    static bool tools_registered = false;

    static edge_volly::Application *app = nullptr;
    if (app == nullptr) {
        std::unique_ptr<edge_volly::Protocol> protocol =
            std::make_unique<edge_volly::WebSocketProtocol>();
        app = new edge_volly::Application(
            display,
            speaker,
            servo,
            network,
            std::move(protocol),
            mcp_server);
    }
    if (!tools_registered) {
        mcp_server.RegisterDefaultTools(display, speaker, servo, app);
        tools_registered = true;
    }

    ESP_ERROR_CHECK(app->Start());
}
