#pragma once

#include <memory>
#include <string>

#include "audio/audio_uplink_pipeline.h"
#include "audio/audio_downlink_pipeline.h"
#include "audio/speaker_output.h"
#include "audio/wake_config.h"
#include "audio/wake_service.h"
#include "app/device_services.h"
#include "app/device_state.h"
#include "control/mcp_server.h"
#include "esp_err.h"
#include "network/network_manager.h"
#include "protocol/protocol.h"

namespace edge_volly {

class Application {
public:
    Application(IStatusDisplay &display,
                ISpeaker &speaker,
                IServoController &servo,
                INetworkManager &network,
                std::unique_ptr<Protocol> protocol,
                McpServer &mcp_server);

    esp_err_t Start();
    void TriggerWakeForTest(const std::string &wake_text = "");
    void TriggerStopForTest(const std::string &reason = "test stop");
    void PostButtonToggle();

private:
    static constexpr size_t kStatusTextMaxLen = 64;
    static constexpr size_t kAppEventPayloadMaxLen = 512;
    static constexpr size_t kToolNameMaxLen = 48;
    // 绝对上限兜底（云端 VAD 负责正常停止）
    static constexpr uint32_t kListeningAutoStopMs = 30000;
    // 多轮对话：TTS 播完后等待用户继续说话的超时
    static constexpr uint32_t kContinueListenTimeoutMs = 600000;

    struct StatusMessage {
        DeviceState state;
        char detail[kStatusTextMaxLen];
    };

    struct ToolExecutionRequest {
        char tool_name[kToolNameMaxLen];
        char arguments_json[kAppEventPayloadMaxLen];
        char response_json[kAppEventPayloadMaxLen];
        char error_text[kStatusTextMaxLen];
    };

    enum class AppEventType {
        kNetworkStatus = 0,
        kProtocolConnected,
        kProtocolDisconnected,
        kProtocolError,
        kIncomingJson,
        kWakeDetected,
        kStopListening,
        kLocalStop,
        kPlaybackFinished,
        kButtonToggle,
    };

    struct AppEvent {
        AppEventType type;
        NetworkState network_state;
        char payload[kAppEventPayloadMaxLen];
    };

    static void StatusDisplayTask(void *arg);
    static void AppEventTask(void *arg);
    static void ToolExecutionTask(void *arg);
    esp_err_t EnsureStatusTaskStarted();
    esp_err_t EnsureAppTaskStarted();
    esp_err_t EnsureToolTaskStarted();
    void EnqueueStatus(DeviceState state, const std::string &detail);
    void PostNetworkStatus(const NetworkStatus &status);
    void PostProtocolConnected();
    void PostProtocolDisconnected();
    void PostProtocolError(const std::string &message);
    void PostIncomingJson(const std::string &payload);
    void HandleNetworkStatus(const NetworkStatus &status);
    void HandleProtocolConnected();
    void HandleProtocolDisconnected();
    void HandleProtocolError(const std::string &message);
    void HandleIncomingJson(const std::string &payload);
    void HandleIncomingMcp(const std::string &payload);
    void HandleWakeDetected(const std::string &wake_text);
    void HandleStopListening(const std::string &reason);
    void HandleLocalStop();
    void HandlePlaybackFinished();
    void HandleButtonToggle();
    void InitBootButton();
    void ProcessSessionTimers();
    void StartListeningSession(const std::string &wake_text);
    void ResumeListening();
    void PauseStreaming(const char *reason);
    void EndSession(const char *reason, bool send_abort, AbortReason abort_reason);
    void PostWakeDetected(const std::string &wake_text);
    void PostStopListening(const std::string &reason);
    void UpdateState(DeviceState state, const std::string &detail = "");

    IStatusDisplay &display_;
    ISpeaker &speaker_;
    IServoController &servo_;
    INetworkManager &network_;
    std::unique_ptr<Protocol> protocol_;
    McpServer &mcp_server_;
    std::unique_ptr<AudioUplinkPipeline> audio_uplink_;
    std::unique_ptr<AudioDownlinkPipeline> audio_downlink_;
    SpeakerOutput speaker_output_;
    std::unique_ptr<WakeService> wake_service_;
    void *status_queue_ = nullptr;
    void *status_task_handle_ = nullptr;
    void *app_event_queue_ = nullptr;
    void *app_task_handle_ = nullptr;
    void *tool_request_queue_ = nullptr;
    void *tool_response_queue_ = nullptr;
    void *tool_task_handle_ = nullptr;
    DeviceState state_ = DeviceState::kBooting;
    bool protocol_started_ = false;
    bool wake_pending_ = false;
    bool streaming_session_active_ = false;
    bool session_alive_ = false;  // 多轮会话是否活跃（从唤醒到显式结束）
    bool pending_stop_after_playback_ = false;  // voice.stop 等待播放完毕后再结束
    uint32_t listening_started_ms_ = 0;
    uint32_t session_started_ms_ = 0;  // 整个会话开始时间
    WakeConfig wake_config_{};
};

}  // namespace edge_volly
