// Wi-Fi 配网
// 当前实现采用“设备自带网页配网”的 SoftAP 方案：
//   - 启动若本地已保存可用凭证，则直接以 STA 模式连接；
//   - 否则开启 SoftAP（默认 SSID = EdgeVolly-XXXXXX），用户访问设备网页完成配网；
//   - 支持添加/更新/删除已保存的 Wi-Fi 网络；
//   - Wi-Fi 凭证由应用自行加密后存储，避免以明文直接落盘。
#pragma once

#include <stdbool.h>
#include "esp_err.h"

#ifdef __cplusplus
extern "C" {
#endif

typedef enum {
    WIFI_PROV_STATE_IDLE = 0,
    WIFI_PROV_STATE_PROVISIONING, // SoftAP 网页模式，等待用户配网
    WIFI_PROV_STATE_CONNECTING,   // STA 正在连接
    WIFI_PROV_STATE_CONNECTED,    // 已连接 AP
    WIFI_PROV_STATE_FAILED,
} wifi_prov_state_t;

typedef void (*wifi_prov_state_cb_t)(wifi_prov_state_t state, const char *info);

// 启动 Wi-Fi。若已保存凭证则尝试连接；否则进入 SoftAP 网页配网模式。
esp_err_t wifi_provision_start(wifi_prov_state_cb_t cb);

// 清除已保存的凭证并重新进入网页配网模式
esp_err_t wifi_provision_reset(void);

// 取得 SoftAP 配网信息（SSID/密码），用于在屏幕上显示或日志提示
const char *wifi_provision_get_softap_ssid(void);
const char *wifi_provision_get_softap_password(void);

#ifdef __cplusplus
}
#endif
