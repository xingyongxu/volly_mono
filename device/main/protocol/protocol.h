#pragma once

#include <cstdint>
#include <functional>
#include <memory>
#include <string>
#include <vector>

namespace edge_volly {

enum class AudioCodecType {
    kPcm16Le = 0,
    kOpus,
};

enum class AbortReason {
    kNone = 0,
    kWakeWordDetected,
};

enum class ListeningMode {
    kAutoStop = 0,
    kManualStop,
    kRealtime,
};

struct AudioStreamPacket {
    AudioCodecType codec = AudioCodecType::kPcm16Le;
    int sample_rate = 0;
    int frame_duration_ms = 0;
    uint32_t timestamp_ms = 0;
    std::vector<uint8_t> payload;
};

class Protocol {
public:
    virtual ~Protocol() = default;

    void OnConnected(std::function<void()> callback);
    void OnDisconnected(std::function<void()> callback);
    void OnNetworkError(std::function<void(const std::string &message)> callback);
    void OnIncomingJson(std::function<void(const std::string &payload)> callback);
    void OnIncomingMcp(std::function<void(const std::string &payload)> callback);
    void OnIncomingAudio(std::function<void(const uint8_t *data, size_t len)> callback);

    virtual bool Start() = 0;
    virtual bool OpenAudioChannel() = 0;
    virtual void CloseAudioChannel(bool send_goodbye = true) = 0;
    virtual bool IsAudioChannelOpened() const = 0;
    virtual bool SendAudio(std::unique_ptr<AudioStreamPacket> packet) = 0;

    virtual void SendWakeWordDetected(const std::string &text);
    virtual void SendStartListening(ListeningMode mode);
    virtual void SendStopListening();
    virtual void SendAbortSpeaking(AbortReason reason);
    virtual void SendMcpMessage(const std::string &payload);

protected:
    void NotifyConnected();
    void NotifyDisconnected();
    void NotifyNetworkError(const std::string &message);
    void NotifyIncomingJson(const std::string &payload);
    void NotifyIncomingMcp(const std::string &payload);
    void NotifyIncomingAudio(const uint8_t *data, size_t len);

    virtual bool SendText(const std::string &text) = 0;

    std::function<void()> on_connected_;
    std::function<void()> on_disconnected_;
    std::function<void(const std::string &message)> on_network_error_;
    std::function<void(const std::string &payload)> on_incoming_json_;
    std::function<void(const std::string &payload)> on_incoming_mcp_;
    std::function<void(const uint8_t *data, size_t len)> on_incoming_audio_;
    std::string session_id_;
};

}  // namespace edge_volly
