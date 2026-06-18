#include "network/network_manager.h"

namespace edge_volly {

WifiProvisioningNetworkManager *WifiProvisioningNetworkManager::instance_ = nullptr;

esp_err_t WifiProvisioningNetworkManager::Start(StateCallback callback) {
    callback_ = std::move(callback);
    instance_ = this;
    return wifi_provision_start(&WifiProvisioningNetworkManager::HandleWifiState);
}

const char *WifiProvisioningNetworkManager::ProvisioningPassword() const {
    return wifi_provision_get_softap_password();
}

void WifiProvisioningNetworkManager::HandleWifiState(wifi_prov_state_t state, const char *info) {
    if (instance_ == nullptr) {
        return;
    }

    switch (state) {
        case WIFI_PROV_STATE_PROVISIONING:
            instance_->Notify(NetworkState::kProvisioning, info);
            break;
        case WIFI_PROV_STATE_CONNECTING:
            instance_->Notify(NetworkState::kConnecting, info);
            break;
        case WIFI_PROV_STATE_CONNECTED:
            instance_->Notify(NetworkState::kConnected, info);
            break;
        case WIFI_PROV_STATE_FAILED:
            instance_->Notify(NetworkState::kFailed, info);
            break;
        case WIFI_PROV_STATE_IDLE:
        default:
            instance_->Notify(NetworkState::kIdle, info);
            break;
    }
}

void WifiProvisioningNetworkManager::Notify(NetworkState state, const char *detail) const {
    if (!callback_) {
        return;
    }
    NetworkStatus status;
    status.state = state;
    status.detail = detail ? detail : "";
    callback_(status);
}

}  // namespace edge_volly
