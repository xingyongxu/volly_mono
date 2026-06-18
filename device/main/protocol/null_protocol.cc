#include "protocol/null_protocol.h"

#include <inttypes.h>

#include "esp_log.h"

namespace edge_volly {

static const char *TAG = "null_protocol";

NullProtocol::NullProtocol(std::string reason) : reason_(std::move(reason)) {}

bool NullProtocol::Start() {
    ESP_LOGW(TAG, "protocol transport disabled: %s", reason_.c_str());
    return false;
}

bool NullProtocol::OpenAudioChannel() {
    ESP_LOGW(TAG, "audio channel requested before transport exists");
    return false;
}

void NullProtocol::CloseAudioChannel(bool send_goodbye) {
    (void)send_goodbye;
}

bool NullProtocol::IsAudioChannelOpened() const {
    return false;
}

bool NullProtocol::SendAudio(std::unique_ptr<AudioStreamPacket> packet) {
    if (packet) {
        ESP_LOGD(TAG, "dropping audio packet codec=%d bytes=%u ts=%" PRIu32,
                 static_cast<int>(packet->codec),
                 static_cast<unsigned>(packet->payload.size()),
                 packet->timestamp_ms);
    }
    return false;
}

bool NullProtocol::SendText(const std::string &text) {
    ESP_LOGD(TAG, "dropping control payload: %s", text.c_str());
    return false;
}

}  // namespace edge_volly
