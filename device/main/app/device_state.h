#pragma once

namespace edge_volly {

enum class DeviceState {
    kBooting = 0,
    kProvisioning,
    kConnectingWifi,
    kWifiConnected,
    kConnectingServer,
    kIdle,
    kListening,
    kSpeaking,
    kReady,
    kError,
};

inline const char *DeviceStateName(DeviceState state) {
    switch (state) {
        case DeviceState::kBooting:
            return "BOOTING";
        case DeviceState::kProvisioning:
            return "PROVISION";
        case DeviceState::kConnectingWifi:
            return "WIFI...";
        case DeviceState::kWifiConnected:
            return "WIFI OK";
        case DeviceState::kConnectingServer:
            return "SERVER...";
        case DeviceState::kIdle:
            return "IDLE";
        case DeviceState::kListening:
            return "LISTEN";
        case DeviceState::kSpeaking:
            return "SPEAK";
        case DeviceState::kReady:
            return "READY";
        case DeviceState::kError:
            return "ERROR";
    }
    return "UNKNOWN";
}

}  // namespace edge_volly
