#include "protocol/protocol.h"

#include "esp_log.h"

namespace edge_volly {

static const char *TAG = "protocol";

void Protocol::OnConnected(std::function<void()> callback) {
    on_connected_ = std::move(callback);
}

void Protocol::OnDisconnected(std::function<void()> callback) {
    on_disconnected_ = std::move(callback);
}

void Protocol::OnNetworkError(std::function<void(const std::string &message)> callback) {
    on_network_error_ = std::move(callback);
}

void Protocol::OnIncomingJson(std::function<void(const std::string &payload)> callback) {
    on_incoming_json_ = std::move(callback);
}

void Protocol::OnIncomingMcp(std::function<void(const std::string &payload)> callback) {
    on_incoming_mcp_ = std::move(callback);
}

void Protocol::OnIncomingAudio(std::function<void(const uint8_t *data, size_t len)> callback) {
    on_incoming_audio_ = std::move(callback);
}

void Protocol::SendWakeWordDetected(const std::string &text) {
    ESP_LOGI(TAG, "send listen detect session=%s text=%s",
             session_id_.c_str(), text.c_str());
    SendText("{\"session_id\":\"" + session_id_ + "\",\"type\":\"listen\",\"state\":\"detect\",\"text\":\"" + text + "\"}");
}

void Protocol::SendStartListening(ListeningMode mode) {
    std::string message = "{\"session_id\":\"" + session_id_ + "\",\"type\":\"listen\",\"state\":\"start\"";
    switch (mode) {
        case ListeningMode::kRealtime:
            message += ",\"mode\":\"realtime\"";
            break;
        case ListeningMode::kManualStop:
            message += ",\"mode\":\"manual\"";
            break;
        case ListeningMode::kAutoStop:
        default:
            message += ",\"mode\":\"auto\"";
            break;
    }
    message += "}";
    ESP_LOGI(TAG, "send listen start mode=%d session=%s",
             static_cast<int>(mode), session_id_.c_str());
    SendText(message);
}

void Protocol::SendStopListening() {
    ESP_LOGI(TAG, "send listen stop session=%s", session_id_.c_str());
    SendText("{\"session_id\":\"" + session_id_ + "\",\"type\":\"listen\",\"state\":\"stop\"}");
}

void Protocol::SendAbortSpeaking(AbortReason reason) {
    std::string message = "{\"session_id\":\"" + session_id_ + "\",\"type\":\"abort\"";
    if (reason == AbortReason::kWakeWordDetected) {
        message += ",\"reason\":\"wake_word_detected\"";
    }
    message += "}";
    SendText(message);
}

void Protocol::SendMcpMessage(const std::string &payload) {
    ESP_LOGI(TAG, "send mcp message session=%s bytes=%u",
             session_id_.c_str(), static_cast<unsigned>(payload.size()));
    SendText("{\"session_id\":\"" + session_id_ + "\",\"type\":\"mcp\",\"payload\":" + payload + "}");
}

void Protocol::NotifyConnected() {
    if (on_connected_) {
        on_connected_();
    }
}

void Protocol::NotifyDisconnected() {
    if (on_disconnected_) {
        on_disconnected_();
    }
}

void Protocol::NotifyNetworkError(const std::string &message) {
    if (on_network_error_) {
        on_network_error_(message);
    }
}

void Protocol::NotifyIncomingJson(const std::string &payload) {
    if (on_incoming_json_) {
        on_incoming_json_(payload);
    }
}

void Protocol::NotifyIncomingMcp(const std::string &payload) {
    if (on_incoming_mcp_) {
        on_incoming_mcp_(payload);
    }
}

void Protocol::NotifyIncomingAudio(const uint8_t *data, size_t len) {
    if (on_incoming_audio_) {
        on_incoming_audio_(data, len);
    }
}

}  // namespace edge_volly
