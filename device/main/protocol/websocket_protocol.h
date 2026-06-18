#pragma once

#include <cstdint>
#include <string>
#include <vector>

#include "esp_event.h"
#include "esp_websocket_client.h"
#include "sdkconfig.h"
#include "freertos/FreeRTOS.h"
#include "freertos/event_groups.h"
#include "freertos/queue.h"
#include "protocol/protocol.h"

namespace edge_volly {

class WebSocketProtocol final : public Protocol {
public:
    WebSocketProtocol();
    ~WebSocketProtocol() override;

    bool Start() override;
    bool OpenAudioChannel() override;
    void CloseAudioChannel(bool send_goodbye = true) override;
    bool IsAudioChannelOpened() const override;
    bool SendAudio(std::unique_ptr<AudioStreamPacket> packet) override;

protected:
    bool SendText(const std::string &text) override;

private:
    enum class ProtocolEventType {
        kStart = 0,
        kConnected,
        kDisconnected,
        kError,
        kData,
        kSendText,
        kSendBinary,
    };

    struct ProtocolEvent {
        ProtocolEventType type = ProtocolEventType::kError;
        int op_code = 0;
        int payload_offset = 0;
        int payload_len = 0;
        int data_len = 0;
        uint8_t *data = nullptr;
        char *text = nullptr;
    };

    static constexpr EventBits_t kEventConnected = 1 << 0;
    static constexpr EventBits_t kEventHello = 1 << 1;
    static constexpr EventBits_t kEventFailed = 1 << 2;
    static constexpr int kTextOpcode = 0x1;
    static constexpr int kBinaryOpcode = 0x2;
    static constexpr size_t kProtocolQueueLength = 32;
    static constexpr size_t kProtocolTaskStackSize = 6144;
    static constexpr TickType_t kProtocolPollTicks = pdMS_TO_TICKS(100);

    static void EventHandler(void *handler_args, esp_event_base_t base,
                             int32_t event_id, void *event_data);
    static void ProtocolTask(void *arg);

    void HandleEvent(int32_t event_id, const esp_websocket_event_data_t *event_data);
    void HandleProtocolEvent(const ProtocolEvent &event);
    void ProcessTimers();
    void HandleConnected();
    void HandleDisconnected();
    void HandleData(const esp_websocket_event_data_t *event_data);
    void HandleDataFragment(int op_code, int payload_offset, int payload_len,
                            const uint8_t *data, size_t data_len);
    void HandleTextMessage(const char *data, size_t len);
    void HandleBinaryMessage(const uint8_t *data, size_t len);
    bool AttemptStartClient();
    void ScheduleReconnect();
    bool InitializeClient();
    bool EnsureProtocolTaskStarted();
    bool PostProtocolEvent(const ProtocolEvent &event);
    void FreeProtocolEvent(ProtocolEvent *event);
    bool WaitForHello();
    std::string BuildHeaders() const;
    std::string BuildHelloMessage() const;
    std::string BuildDeviceId() const;
    std::string BuildClientId() const;
    void ResetBuffers();

    EventGroupHandle_t event_group_ = nullptr;
    QueueHandle_t protocol_queue_ = nullptr;
    TaskHandle_t protocol_task_handle_ = nullptr;
    esp_websocket_client_handle_t client_ = nullptr;
    std::string headers_;
    std::vector<char> text_buffer_;
    std::vector<uint8_t> binary_buffer_;
    TickType_t hello_deadline_ticks_ = 0;
    TickType_t reconnect_deadline_ticks_ = 0;
    bool session_enabled_ = false;
    bool hello_pending_ = false;
    bool reconnect_scheduled_ = false;
    bool connected_ = false;
    int protocol_version_ = CONFIG_EDGE_VOLLY_WEBSOCKET_PROTOCOL_VERSION;
};

}  // namespace edge_volly
