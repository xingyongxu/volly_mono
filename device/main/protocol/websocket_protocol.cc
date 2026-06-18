#include "protocol/websocket_protocol.h"

#include <cstdlib>
#include <cstring>
#include <cstdio>

#include "cJSON.h"
#include "esp_event.h"
#include "esp_log.h"
#include "esp_mac.h"
#include "esp_websocket_client.h"

namespace edge_volly {

static const char *TAG = "ws_protocol";
static constexpr int kHelloFrameDurationMs = 60;
static constexpr int kSendTimeoutTicks = 1000 / portTICK_PERIOD_MS;

extern const char ca_crt_start[] asm("_binary_ca_crt_start");

WebSocketProtocol::WebSocketProtocol() {
    event_group_ = xEventGroupCreate();
}

WebSocketProtocol::~WebSocketProtocol() {
    CloseAudioChannel(false);
    if (protocol_task_handle_ != nullptr) {
        vTaskDelete(protocol_task_handle_);
        protocol_task_handle_ = nullptr;
    }
    if (protocol_queue_ != nullptr) {
        ProtocolEvent event{};
        while (xQueueReceive(protocol_queue_, &event, 0) == pdTRUE) {
            FreeProtocolEvent(&event);
        }
        vQueueDelete(protocol_queue_);
        protocol_queue_ = nullptr;
    }
    if (event_group_ != nullptr) {
        vEventGroupDelete(event_group_);
        event_group_ = nullptr;
    }
}

bool WebSocketProtocol::Start() {
    return OpenAudioChannel();
}

bool WebSocketProtocol::OpenAudioChannel() {
    if (session_enabled_) {
        return true;
    }
    ESP_LOGI(TAG, "protocol session start requested");
    if (!EnsureProtocolTaskStarted()) {
        NotifyNetworkError("failed to start protocol session task");
        return false;
    }
    ProtocolEvent event{};
    event.type = ProtocolEventType::kStart;
    if (!PostProtocolEvent(event)) {
        NotifyNetworkError("failed to post protocol start event");
        return false;
    }
    return true;
}

void WebSocketProtocol::CloseAudioChannel(bool send_goodbye) {
    (void)send_goodbye;
    session_enabled_ = false;
    connected_ = false;
    hello_pending_ = false;
    reconnect_scheduled_ = false;
    ResetBuffers();
    if (event_group_ != nullptr) {
        xEventGroupClearBits(event_group_, kEventConnected | kEventHello | kEventFailed);
    }
    if (client_ != nullptr) {
        esp_websocket_client_stop(client_);
        esp_websocket_client_destroy(client_);
        client_ = nullptr;
    }
}

bool WebSocketProtocol::IsAudioChannelOpened() const {
    return client_ != nullptr && connected_ && esp_websocket_client_is_connected(client_);
}

bool WebSocketProtocol::SendAudio(std::unique_ptr<AudioStreamPacket> packet) {
    if (!IsAudioChannelOpened() || !packet || packet->payload.empty()) {
        return false;
    }
    ProtocolEvent event{};
    event.type = ProtocolEventType::kSendBinary;
    event.data_len = static_cast<int>(packet->payload.size());
    event.data = static_cast<uint8_t *>(std::malloc(packet->payload.size()));
    if (event.data == nullptr) {
        NotifyNetworkError("failed to allocate websocket binary event");
        return false;
    }
    std::memcpy(event.data, packet->payload.data(), packet->payload.size());
    if (!PostProtocolEvent(event)) {
        std::free(event.data);
        NotifyNetworkError("failed to queue websocket binary");
        return false;
    }
    return true;
}

bool WebSocketProtocol::SendText(const std::string &text) {
    if (!session_enabled_ || !connected_ || !EnsureProtocolTaskStarted()) {
        return false;
    }
    ProtocolEvent event{};
    event.type = ProtocolEventType::kSendText;
    event.text = static_cast<char *>(std::malloc(text.size() + 1));
    if (event.text == nullptr) {
        NotifyNetworkError("failed to allocate protocol text event");
        return false;
    }
    std::memcpy(event.text, text.c_str(), text.size() + 1);
    if (!PostProtocolEvent(event)) {
        std::free(event.text);
        NotifyNetworkError("failed to queue websocket text");
        return false;
    }
    return true;
}

void WebSocketProtocol::EventHandler(void *handler_args, esp_event_base_t base,
                                     int32_t event_id, void *event_data) {
    (void)base;
    auto *self = static_cast<WebSocketProtocol *>(handler_args);
    if (self == nullptr) {
        return;
    }
    self->HandleEvent(event_id,
                      static_cast<const esp_websocket_event_data_t *>(event_data));
}

void WebSocketProtocol::ProtocolTask(void *arg) {
    auto *self = static_cast<WebSocketProtocol *>(arg);
    if (self == nullptr || self->protocol_queue_ == nullptr) {
        vTaskDelete(nullptr);
        return;
    }

    ProtocolEvent event{};
    while (true) {
        if (xQueueReceive(self->protocol_queue_, &event, kProtocolPollTicks) == pdTRUE) {
            self->HandleProtocolEvent(event);
            self->FreeProtocolEvent(&event);
        }
        self->ProcessTimers();
    }
}

void WebSocketProtocol::HandleEvent(int32_t event_id,
                                    const esp_websocket_event_data_t *event_data) {
    ProtocolEvent event{};
    switch (event_id) {
        case WEBSOCKET_EVENT_CONNECTED:
            event.type = ProtocolEventType::kConnected;
            break;
        case WEBSOCKET_EVENT_DISCONNECTED:
        case WEBSOCKET_EVENT_CLOSED:
            event.type = ProtocolEventType::kDisconnected;
            break;
        case WEBSOCKET_EVENT_ERROR:
            event.type = ProtocolEventType::kError;
            break;
        case WEBSOCKET_EVENT_DATA:
            if (event_data == nullptr) {
                return;
            }
            // Fast path: complete binary frames go directly to audio pipeline,
            // bypassing the protocol queue to avoid overflow during TTS bursts.
            if (event_data->op_code == kBinaryOpcode &&
                event_data->payload_offset == 0 &&
                event_data->data_len == event_data->payload_len &&
                event_data->data_ptr != nullptr && event_data->data_len > 0) {
                NotifyIncomingAudio(
                    reinterpret_cast<const uint8_t *>(event_data->data_ptr),
                    static_cast<size_t>(event_data->data_len));
                return;
            }
            event.type = ProtocolEventType::kData;
            event.op_code = event_data->op_code;
            event.payload_offset = event_data->payload_offset;
            event.payload_len = event_data->payload_len;
            event.data_len = event_data->data_len;
            if (event.data_len > 0 && event_data->data_ptr != nullptr) {
                event.data = static_cast<uint8_t *>(std::malloc(static_cast<size_t>(event.data_len)));
                if (event.data == nullptr) {
                    ESP_LOGE(TAG, "failed to allocate protocol event buffer");
                    if (event_group_ != nullptr) {
                        xEventGroupSetBits(event_group_, kEventFailed);
                    }
                    NotifyNetworkError("protocol event allocation failed");
                    return;
                }
                std::memcpy(event.data, event_data->data_ptr, static_cast<size_t>(event.data_len));
            }
            break;
        default:
            return;
    }

    if (!PostProtocolEvent(event)) {
        FreeProtocolEvent(&event);
        ESP_LOGW(TAG, "protocol event queue full, dropping event %ld",
                 static_cast<long>(event_id));
    }
}

void WebSocketProtocol::HandleProtocolEvent(const ProtocolEvent &event) {
    static uint32_t s_text_send_count = 0;
    switch (event.type) {
        case ProtocolEventType::kStart:
            session_enabled_ = true;
            reconnect_scheduled_ = false;
            AttemptStartClient();
            break;
        case ProtocolEventType::kConnected:
            HandleConnected();
            break;
        case ProtocolEventType::kDisconnected:
            HandleDisconnected();
            break;
        case ProtocolEventType::kError:
            ESP_LOGW(TAG, "websocket error event");
            if (event_group_ != nullptr) {
                xEventGroupSetBits(event_group_, kEventFailed);
            }
            NotifyNetworkError("websocket error");
            break;
        case ProtocolEventType::kData:
            HandleDataFragment(event.op_code, event.payload_offset, event.payload_len,
                               event.data, static_cast<size_t>(event.data_len));
            break;
        case ProtocolEventType::kSendText:
            if (!IsAudioChannelOpened() || event.text == nullptr) {
                break;
            }
            ++s_text_send_count;
            ESP_LOGI(TAG, "tx text #%u bytes=%u", static_cast<unsigned>(s_text_send_count),
                     static_cast<unsigned>(std::strlen(event.text)));
            if (esp_websocket_client_send_text(client_, event.text,
                                               static_cast<int>(std::strlen(event.text)),
                                               kSendTimeoutTicks) < 0) {
                ESP_LOGE(TAG, "failed to send text frame");
                NotifyNetworkError("failed to send websocket text");
            }
            break;
        case ProtocolEventType::kSendBinary:
            if (!IsAudioChannelOpened() || event.data == nullptr || event.data_len <= 0) {
                break;
            }
            if (esp_websocket_client_send_bin(client_,
                                              reinterpret_cast<const char *>(event.data),
                                              event.data_len,
                                              kSendTimeoutTicks) < 0) {
                ESP_LOGE(TAG, "failed to send binary frame");
                NotifyNetworkError("failed to send websocket binary");
            }
            break;
    }
}

void WebSocketProtocol::ProcessTimers() {
    if (!session_enabled_) {
        return;
    }

    TickType_t now = xTaskGetTickCount();
    if (hello_pending_ && static_cast<int32_t>(now - hello_deadline_ticks_) >= 0) {
        hello_pending_ = false;
        connected_ = false;
        ESP_LOGW(TAG, "hello timeout, stopping client and scheduling reconnect");
        NotifyNetworkError("server hello timeout");
        if (client_ != nullptr) {
            esp_websocket_client_stop(client_);
        }
        ScheduleReconnect();
        return;
    }

    if (reconnect_scheduled_ && static_cast<int32_t>(now - reconnect_deadline_ticks_) >= 0) {
        reconnect_scheduled_ = false;
        ESP_LOGI(TAG, "reconnect deadline reached, restarting websocket client");
        AttemptStartClient();
    }
}

void WebSocketProtocol::HandleConnected() {
    connected_ = true;
    hello_pending_ = true;
    reconnect_scheduled_ = false;
    hello_deadline_ticks_ = xTaskGetTickCount() +
                            pdMS_TO_TICKS(CONFIG_EDGE_VOLLY_WEBSOCKET_HELLO_TIMEOUT_MS);
    ESP_LOGI(TAG, "websocket connected, sending hello");
    if (event_group_ != nullptr) {
        xEventGroupSetBits(event_group_, kEventConnected);
    }
    const std::string hello = BuildHelloMessage();
    int sent = esp_websocket_client_send_text(
        client_, hello.c_str(), static_cast<int>(hello.size()), kSendTimeoutTicks);
    if (sent != static_cast<int>(hello.size())) {
        ESP_LOGE(TAG, "failed to send hello");
        hello_pending_ = false;
        if (event_group_ != nullptr) {
            xEventGroupSetBits(event_group_, kEventFailed);
        }
        NotifyNetworkError("failed to send hello");
        ScheduleReconnect();
    }
}

void WebSocketProtocol::HandleDisconnected() {
    const bool was_connected = connected_ && !hello_pending_;
    connected_ = false;
    hello_pending_ = false;
    ESP_LOGW(TAG, "websocket disconnected was_connected=%d session_enabled=%d",
             was_connected ? 1 : 0, session_enabled_ ? 1 : 0);
    if (event_group_ != nullptr) {
        xEventGroupSetBits(event_group_, kEventFailed);
    }
    if (was_connected) {
        NotifyDisconnected();
    }
    if (session_enabled_) {
        ScheduleReconnect();
    }
}

void WebSocketProtocol::HandleData(const esp_websocket_event_data_t *event_data) {
    if (event_data == nullptr) {
        return;
    }
    HandleDataFragment(event_data->op_code, event_data->payload_offset,
                       event_data->payload_len,
                       reinterpret_cast<const uint8_t *>(event_data->data_ptr),
                       static_cast<size_t>(event_data->data_len));
}

void WebSocketProtocol::HandleDataFragment(int op_code, int payload_offset, int payload_len,
                                           const uint8_t *data, size_t data_len) {
    if (op_code == kTextOpcode) {
        if (payload_offset == 0) {
            text_buffer_.assign(static_cast<size_t>(payload_len), '\0');
        }
        if (payload_offset + static_cast<int>(data_len) <= payload_len &&
            !text_buffer_.empty() && data != nullptr) {
            std::memcpy(text_buffer_.data() + payload_offset,
                        data,
                        data_len);
        }
        if (payload_offset + static_cast<int>(data_len) == payload_len) {
            HandleTextMessage(text_buffer_.data(), text_buffer_.size());
            text_buffer_.clear();
        }
    } else if (op_code == kBinaryOpcode) {
        if (payload_offset == 0) {
            binary_buffer_.assign(static_cast<size_t>(payload_len), 0);
        }
        if (payload_offset + static_cast<int>(data_len) <= payload_len &&
            !binary_buffer_.empty() && data != nullptr) {
            std::memcpy(binary_buffer_.data() + payload_offset,
                        data,
                        data_len);
        }
        if (payload_offset + static_cast<int>(data_len) == payload_len) {
            HandleBinaryMessage(binary_buffer_.data(), binary_buffer_.size());
            binary_buffer_.clear();
        }
    }
}

void WebSocketProtocol::HandleTextMessage(const char *data, size_t len) {
    cJSON *root = cJSON_ParseWithLength(data, len);
    if (root == nullptr) {
        ESP_LOGW(TAG, "invalid json message from server");
        return;
    }

    cJSON *type = cJSON_GetObjectItem(root, "type");
    if (!cJSON_IsString(type)) {
        cJSON_Delete(root);
        return;
    }

    if (std::strcmp(type->valuestring, "hello") == 0) {
        cJSON *transport = cJSON_GetObjectItem(root, "transport");
        if (cJSON_IsString(transport) && std::strcmp(transport->valuestring, "websocket") == 0) {
            cJSON *session_id = cJSON_GetObjectItem(root, "session_id");
            if (cJSON_IsString(session_id)) {
                session_id_ = session_id->valuestring;
            }
            hello_pending_ = false;
            reconnect_scheduled_ = false;
            ESP_LOGI(TAG, "server hello accepted session=%s", session_id_.c_str());
            if (event_group_ != nullptr) {
                xEventGroupSetBits(event_group_, kEventHello);
            }
            NotifyConnected();
        } else {
            hello_pending_ = false;
            ESP_LOGW(TAG, "server hello transport unsupported");
            NotifyNetworkError("server returned unsupported transport");
            if (event_group_ != nullptr) {
                xEventGroupSetBits(event_group_, kEventFailed);
            }
            ScheduleReconnect();
        }
    } else {
        char *json = cJSON_PrintUnformatted(root);
        if (json != nullptr) {
            NotifyIncomingJson(json);
            cJSON_free(json);
        }
    }

    cJSON_Delete(root);
}

void WebSocketProtocol::HandleBinaryMessage(const uint8_t *data, size_t len) {
    NotifyIncomingAudio(data, len);
}

bool WebSocketProtocol::InitializeClient() {
    if (client_ != nullptr) {
        return true;
    }

    if (CONFIG_EDGE_VOLLY_WEBSOCKET_URL[0] == '\0') {
        NotifyNetworkError("websocket url is empty, configure menuconfig first");
        return false;
    }

    protocol_version_ = CONFIG_EDGE_VOLLY_WEBSOCKET_PROTOCOL_VERSION;
    ResetBuffers();
    if (event_group_ != nullptr) {
        xEventGroupClearBits(event_group_, kEventConnected | kEventHello | kEventFailed);
    }

    headers_ = BuildHeaders();
    esp_websocket_client_config_t config = {};
    config.uri = CONFIG_EDGE_VOLLY_WEBSOCKET_URL;
    config.headers = headers_.c_str();
    config.disable_auto_reconnect = true;
    config.network_timeout_ms = CONFIG_EDGE_VOLLY_WEBSOCKET_HELLO_TIMEOUT_MS;
    config.reconnect_timeout_ms = 5000;
    config.task_stack = 6144;
    config.buffer_size = 1024;
    if (std::strncmp(CONFIG_EDGE_VOLLY_WEBSOCKET_URL, "wss://", 6) == 0) {
        config.cert_pem = ca_crt_start;
    }

    client_ = esp_websocket_client_init(&config);
    if (client_ == nullptr) {
        NotifyNetworkError("failed to initialize websocket client");
        return false;
    }

    esp_err_t err = esp_websocket_register_events(
        client_, WEBSOCKET_EVENT_ANY, &WebSocketProtocol::EventHandler, this);
    if (err != ESP_OK) {
        ESP_LOGE(TAG, "failed to register websocket events: %s", esp_err_to_name(err));
        NotifyNetworkError("failed to register websocket events");
        esp_websocket_client_destroy(client_);
        client_ = nullptr;
        return false;
    }

    return true;
}

bool WebSocketProtocol::AttemptStartClient() {
    if (!session_enabled_) {
        return false;
    }
    ESP_LOGI(TAG, "attempt websocket start url=%s", CONFIG_EDGE_VOLLY_WEBSOCKET_URL);
    if (!InitializeClient()) {
        ScheduleReconnect();
        return false;
    }
    ResetBuffers();
    connected_ = false;
    hello_pending_ = false;
    if (event_group_ != nullptr) {
        xEventGroupClearBits(event_group_, kEventConnected | kEventHello | kEventFailed);
    }
    esp_err_t err = esp_websocket_client_start(client_);
    if (err != ESP_OK) {
        ESP_LOGE(TAG, "failed to start websocket client: %s", esp_err_to_name(err));
        NotifyNetworkError("failed to start websocket");
        ScheduleReconnect();
        return false;
    }
    return true;
}

void WebSocketProtocol::ScheduleReconnect() {
    if (!session_enabled_) {
        return;
    }
    reconnect_scheduled_ = true;
    reconnect_deadline_ticks_ = xTaskGetTickCount() + pdMS_TO_TICKS(5000);
    ESP_LOGI(TAG, "schedule reconnect after 5000 ms");
}

bool WebSocketProtocol::EnsureProtocolTaskStarted() {
    if (protocol_queue_ == nullptr) {
        protocol_queue_ = xQueueCreate(kProtocolQueueLength, sizeof(ProtocolEvent));
        if (protocol_queue_ == nullptr) {
            return false;
        }
    }
    if (protocol_task_handle_ == nullptr) {
        BaseType_t ok = xTaskCreate(&WebSocketProtocol::ProtocolTask,
                                    "protocol_session",
                                    kProtocolTaskStackSize,
                                    this,
                                    tskIDLE_PRIORITY + 2,
                                    &protocol_task_handle_);
        if (ok != pdPASS) {
            protocol_task_handle_ = nullptr;
            return false;
        }
    }
    return true;
}

bool WebSocketProtocol::PostProtocolEvent(const ProtocolEvent &event) {
    if (protocol_queue_ == nullptr) {
        return false;
    }
    return xQueueSend(protocol_queue_, &event, 0) == pdTRUE;
}

void WebSocketProtocol::FreeProtocolEvent(ProtocolEvent *event) {
    if (event == nullptr) {
        return;
    }
    if (event->data != nullptr) {
        std::free(event->data);
        event->data = nullptr;
    }
    if (event->text != nullptr) {
        std::free(event->text);
        event->text = nullptr;
    }
}

bool WebSocketProtocol::WaitForHello() {
    if (event_group_ == nullptr) {
        return false;
    }
    EventBits_t bits = xEventGroupWaitBits(
        event_group_, kEventHello | kEventFailed, pdFALSE, pdFALSE,
        pdMS_TO_TICKS(CONFIG_EDGE_VOLLY_WEBSOCKET_HELLO_TIMEOUT_MS));
    if ((bits & kEventHello) != 0) {
        return true;
    }
    NotifyNetworkError("server hello timeout");
    CloseAudioChannel(false);
    return false;
}

std::string WebSocketProtocol::BuildHeaders() const {
    std::string headers;
    std::string token = CONFIG_EDGE_VOLLY_WEBSOCKET_TOKEN;
    if (!token.empty()) {
        if (token.find(' ') == std::string::npos) {
            token = "Bearer " + token;
        }
        headers += "Authorization: " + token + "\r\n";
    }
    headers += "Protocol-Version: " + std::to_string(protocol_version_) + "\r\n";
    headers += "Device-Id: " + BuildDeviceId() + "\r\n";
    headers += "Client-Id: " + BuildClientId() + "\r\n";
    return headers;
}

std::string WebSocketProtocol::BuildHelloMessage() const {
    cJSON *root = cJSON_CreateObject();
    cJSON_AddStringToObject(root, "type", "hello");
    cJSON_AddNumberToObject(root, "version", protocol_version_);
    cJSON_AddStringToObject(root, "transport", "websocket");

    cJSON *features = cJSON_CreateObject();
    cJSON_AddBoolToObject(features, "mcp", true);
    cJSON_AddItemToObject(root, "features", features);

    cJSON *audio_params = cJSON_CreateObject();
    cJSON_AddStringToObject(audio_params, "format", "opus");
    cJSON_AddNumberToObject(audio_params, "sample_rate", 16000);
    cJSON_AddNumberToObject(audio_params, "channels", 1);
    cJSON_AddNumberToObject(audio_params, "frame_duration", kHelloFrameDurationMs);
    cJSON_AddItemToObject(root, "audio_params", audio_params);

    char *json = cJSON_PrintUnformatted(root);
    std::string output = json ? json : "{}";
    ESP_LOGI(TAG, "hello message: %s", output.c_str());
    cJSON_free(json);
    cJSON_Delete(root);
    return output;
}

std::string WebSocketProtocol::BuildDeviceId() const {
#ifdef CONFIG_EDGE_VOLLY_DEVICE_ID
    if (CONFIG_EDGE_VOLLY_DEVICE_ID[0] != '\0') {
        return CONFIG_EDGE_VOLLY_DEVICE_ID;
    }
#endif

    uint8_t mac[6] = {0};
    esp_read_mac(mac, ESP_MAC_WIFI_STA);
    char buf[13];
    std::snprintf(buf, sizeof(buf), "%02X%02X%02X%02X%02X%02X",
                  mac[0], mac[1], mac[2], mac[3], mac[4], mac[5]);
    return buf;
}

std::string WebSocketProtocol::BuildClientId() const {
    return "edge_volly-" + BuildDeviceId();
}

void WebSocketProtocol::ResetBuffers() {
    text_buffer_.clear();
    binary_buffer_.clear();
}

}  // namespace edge_volly
