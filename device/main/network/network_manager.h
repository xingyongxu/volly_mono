#pragma once

#include <functional>
#include <string>

#include "esp_err.h"
#include "wifi/wifi_provision.h"

namespace edge_volly {

enum class NetworkState {
    kIdle = 0,
    kProvisioning,
    kConnecting,
    kConnected,
    kFailed,
};

struct NetworkStatus {
    NetworkState state = NetworkState::kIdle;
    std::string detail;
};

class INetworkManager {
public:
    using StateCallback = std::function<void(const NetworkStatus &status)>;

    virtual ~INetworkManager() = default;
    virtual esp_err_t Start(StateCallback callback) = 0;
    virtual const char *ProvisioningPassword() const = 0;
};

class WifiProvisioningNetworkManager final : public INetworkManager {
public:
    WifiProvisioningNetworkManager() = default;

    esp_err_t Start(StateCallback callback) override;
    const char *ProvisioningPassword() const override;

private:
    static void HandleWifiState(wifi_prov_state_t state, const char *info);
    void Notify(NetworkState state, const char *detail) const;

    static WifiProvisioningNetworkManager *instance_;
    StateCallback callback_;
};

}  // namespace edge_volly
