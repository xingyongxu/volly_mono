#include "wifi_provision.h"

#include <algorithm>
#include <cstdio>
#include <cstring>
#include <string>
#include <vector>

#include "cJSON.h"
#include "esp_event.h"
#include "esp_http_server.h"
#include "esp_log.h"
#include "esp_mac.h"
#include "esp_netif.h"
#include "esp_wifi.h"
#include "freertos/FreeRTOS.h"
#include "freertos/semphr.h"
#include "wifi/credentials_store.h"

static const char *TAG = "wifi_portal";

#ifndef CONFIG_EDGE_VOLLY_WIFI_AP_SSID_PREFIX
#define CONFIG_EDGE_VOLLY_WIFI_AP_SSID_PREFIX "EdgeVolly-"
#endif
#ifndef CONFIG_EDGE_VOLLY_WIFI_AP_PASSWORD
#define CONFIG_EDGE_VOLLY_WIFI_AP_PASSWORD "12345678"
#endif

namespace {

using edge_volly::wifi::CredentialsStore;
using edge_volly::wifi::StoredCredential;

constexpr size_t kMaxStoredNetworks = 8;
constexpr size_t kInvalidCredentialIndex = static_cast<size_t>(-1);
constexpr int kReconnectRetryLimit = 3;

const char kPortalPage[] = R"HTML(
<!doctype html>
<html>
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Edge Volly Wi-Fi</title>
<style>
body{font-family:-apple-system,BlinkMacSystemFont,sans-serif;margin:20px;background:#f5f5f7;color:#111}
.card{background:#fff;border-radius:12px;padding:16px;box-shadow:0 2px 12px rgba(0,0,0,.08);margin-bottom:16px}
input,button{font-size:16px;padding:10px;border-radius:8px;border:1px solid #ccc}
input{width:100%;box-sizing:border-box;margin:6px 0 12px}
button{background:#0a84ff;color:#fff;border:none;cursor:pointer}
button.secondary{background:#666}
ul{padding-left:18px}
li{margin:8px 0}
.small{color:#666;font-size:14px}
.row{display:flex;gap:8px;flex-wrap:wrap}
.row>*{flex:1}
</style>
</head>
<body>
<div class="card">
<h2>Edge Volly Wi-Fi 配网</h2>
<div id="status">加载中...</div>
<div class="small">连接设备热点后，访问 <b>http://192.168.4.1/</b> 即可进入此页面。</div>
</div>
<div class="card">
<h3>添加或更新网络</h3>
<form id="addForm">
<label>SSID</label>
<input id="ssid" maxlength="32" required>
<label>密码</label>
<input id="password" type="password" maxlength="64" placeholder="开放网络可留空">
<button type="submit">保存并连接</button>
</form>
<div class="small">密码不会以明文直接存储在设备的应用配置区。</div>
</div>
<div class="card">
<h3>已保存网络</h3>
<ul id="saved"></ul>
</div>
<div class="card">
<h3>附近网络</h3>
<button class="secondary" onclick="scanNetworks()">扫描</button>
<ul id="scan"></ul>
</div>
<script>
async function request(url, options) {
  const response = await fetch(url, Object.assign({headers:{'Content-Type':'application/json'}}, options || {}));
  if (!response.ok) throw new Error(await response.text());
  return response.json();
}
function setStatus(state) {
  const text = [];
  text.push('热点: ' + state.ap_ssid + ' / 密码: ' + state.ap_password);
  if (state.connected) {
    text.push('已连接: ' + (state.connected_ssid || '-') + ' (' + (state.ip || '-') + ')');
  } else if (state.connecting_ssid) {
    text.push('正在连接: ' + state.connecting_ssid);
  } else {
    text.push('当前未连接路由器');
  }
  if (state.last_error) text.push('最近错误: ' + state.last_error);
  document.getElementById('status').innerHTML = text.join('<br>');
}
function renderSaved(state) {
  const saved = document.getElementById('saved');
  saved.innerHTML = '';
  if (!state.saved.length) {
    const li = document.createElement('li');
    li.textContent = '暂无已保存网络';
    saved.appendChild(li);
    return;
  }
  state.saved.forEach(item => {
    const li = document.createElement('li');
    const name = document.createElement('span');
    name.textContent = item.ssid;
    const btn = document.createElement('button');
    btn.className = 'secondary';
    btn.textContent = '删除';
    btn.style.marginLeft = '8px';
    btn.onclick = async () => {
      await request('/api/networks', {method:'DELETE', body:JSON.stringify({ssid:item.ssid})});
      await refreshState();
    };
    li.appendChild(name);
    li.appendChild(btn);
    saved.appendChild(li);
  });
}
async function refreshState() {
  const state = await request('/api/state');
  setStatus(state);
  renderSaved(state);
}
async function scanNetworks() {
  const result = await request('/api/scan');
  const root = document.getElementById('scan');
  root.innerHTML = '';
  if (!result.networks.length) {
    const li = document.createElement('li');
    li.textContent = '未发现网络';
    root.appendChild(li);
    return;
  }
  result.networks.forEach(item => {
    const li = document.createElement('li');
    const link = document.createElement('button');
    link.textContent = item.ssid + ' (' + item.rssi + ' dBm, ' + item.auth + ')';
    link.className = 'secondary';
    link.onclick = () => { document.getElementById('ssid').value = item.ssid; };
    li.appendChild(link);
    root.appendChild(li);
  });
}
document.getElementById('addForm').addEventListener('submit', async (event) => {
  event.preventDefault();
  await request('/api/networks', {
    method:'POST',
    body:JSON.stringify({
      ssid:document.getElementById('ssid').value,
      password:document.getElementById('password').value,
    })
  });
  document.getElementById('password').value = '';
  await refreshState();
});
refreshState();
setInterval(refreshState, 3000);
</script>
</body>
</html>
)HTML";

static char s_ap_ssid[33] = {0};
static const char s_ap_pwd[] = CONFIG_EDGE_VOLLY_WIFI_AP_PASSWORD;
static wifi_prov_state_cb_t s_state_cb = nullptr;
static esp_netif_t *s_sta_netif = nullptr;
static esp_netif_t *s_ap_netif = nullptr;
static httpd_handle_t s_httpd = nullptr;
static SemaphoreHandle_t s_mutex = nullptr;
static bool s_wifi_initialized = false;
static bool s_wifi_started = false;
static bool s_portal_active = false;
static bool s_sta_connected = false;
static size_t s_active_credential_index = kInvalidCredentialIndex;
static int s_reconnect_attempts = 0;
static std::string s_current_ssid;
static std::string s_ip_address;
static std::string s_last_error;
static CredentialsStore s_store;
static std::vector<StoredCredential> s_credentials;

class ScopedLock {
public:
    ScopedLock() {
        if (s_mutex != nullptr) {
            xSemaphoreTake(s_mutex, portMAX_DELAY);
        }
    }
    ~ScopedLock() {
        if (s_mutex != nullptr) {
            xSemaphoreGive(s_mutex);
        }
    }
};

static void notify(wifi_prov_state_t state, const char *info) {
    if (s_state_cb != nullptr) {
        s_state_cb(state, info);
    }
}

static void build_softap_ssid(void) {
    uint8_t mac[6] = {0};
    esp_read_mac(mac, ESP_MAC_WIFI_SOFTAP);
    std::snprintf(s_ap_ssid, sizeof(s_ap_ssid), "%s%02X%02X%02X",
                  CONFIG_EDGE_VOLLY_WIFI_AP_SSID_PREFIX, mac[3], mac[4], mac[5]);
}

static esp_err_t load_credentials_locked() {
    return s_store.Load(&s_credentials);
}

static size_t find_credential_index_locked(const std::string &ssid) {
    for (size_t i = 0; i < s_credentials.size(); ++i) {
        if (s_credentials[i].ssid == ssid) {
            return i;
        }
    }
    return kInvalidCredentialIndex;
}

static const char *auth_mode_name(wifi_auth_mode_t auth_mode) {
    switch (auth_mode) {
        case WIFI_AUTH_OPEN:
            return "OPEN";
        case WIFI_AUTH_WEP:
            return "WEP";
        case WIFI_AUTH_WPA_PSK:
            return "WPA";
        case WIFI_AUTH_WPA2_PSK:
            return "WPA2";
        case WIFI_AUTH_WPA_WPA2_PSK:
            return "WPA/WPA2";
        case WIFI_AUTH_WPA3_PSK:
            return "WPA3";
        case WIFI_AUTH_WPA2_WPA3_PSK:
            return "WPA2/WPA3";
        default:
            return "UNKNOWN";
    }
}

static esp_err_t send_json_response(httpd_req_t *req, cJSON *root) {
    char *json = cJSON_PrintUnformatted(root);
    if (json == nullptr) {
        return ESP_ERR_NO_MEM;
    }
    httpd_resp_set_type(req, "application/json");
    esp_err_t err = httpd_resp_sendstr(req, json);
    cJSON_free(json);
    return err;
}

static esp_err_t send_error_response(httpd_req_t *req, int status_code, const char *message) {
    if (status_code == 400) {
        httpd_resp_set_status(req, "400 Bad Request");
    } else if (status_code == 500) {
        httpd_resp_set_status(req, "500 Internal Server Error");
    }
    cJSON *root = cJSON_CreateObject();
    cJSON_AddStringToObject(root, "error", message);
    esp_err_t err = send_json_response(req, root);
    cJSON_Delete(root);
    return err;
}

static esp_err_t read_request_body(httpd_req_t *req, std::string *body) {
    if (body == nullptr) {
        return ESP_ERR_INVALID_ARG;
    }
    body->clear();
    body->reserve(req->content_len > 0 ? req->content_len : 0);

    int remaining = req->content_len;
    while (remaining > 0) {
        char chunk[128];
        int received = httpd_req_recv(req, chunk, std::min<int>(remaining, sizeof(chunk)));
        if (received <= 0) {
            return ESP_FAIL;
        }
        body->append(chunk, received);
        remaining -= received;
    }
    return ESP_OK;
}

static esp_err_t start_webserver_locked();
static void stop_webserver_locked();
static esp_err_t begin_portal_locked();
static esp_err_t attempt_connect_locked(size_t index, const char *reason);
static void event_handler(void *arg, esp_event_base_t base,
                          int32_t id, void *data);

static esp_err_t root_get_handler(httpd_req_t *req) {
    httpd_resp_set_type(req, "text/html");
    return httpd_resp_send(req, kPortalPage, HTTPD_RESP_USE_STRLEN);
}

static esp_err_t state_get_handler(httpd_req_t *req) {
    cJSON *root = cJSON_CreateObject();
    ScopedLock lock;
    cJSON_AddStringToObject(root, "ap_ssid", s_ap_ssid);
    cJSON_AddStringToObject(root, "ap_password", s_ap_pwd);
    cJSON_AddBoolToObject(root, "portal_active", s_portal_active);
    cJSON_AddBoolToObject(root, "connected", s_sta_connected);
    cJSON_AddStringToObject(root, "connected_ssid", s_sta_connected ? s_current_ssid.c_str() : "");
    cJSON_AddStringToObject(root, "connecting_ssid", !s_sta_connected ? s_current_ssid.c_str() : "");
    cJSON_AddStringToObject(root, "ip", s_ip_address.c_str());
    cJSON_AddStringToObject(root, "last_error", s_last_error.c_str());
    cJSON *saved = cJSON_CreateArray();
    for (const auto &credential : s_credentials) {
        cJSON *item = cJSON_CreateObject();
        cJSON_AddStringToObject(item, "ssid", credential.ssid.c_str());
        cJSON_AddItemToArray(saved, item);
    }
    cJSON_AddItemToObject(root, "saved", saved);
    esp_err_t err = send_json_response(req, root);
    cJSON_Delete(root);
    return err;
}

static esp_err_t scan_get_handler(httpd_req_t *req) {
    wifi_scan_config_t scan_config = {};
    esp_err_t err = esp_wifi_scan_start(&scan_config, true);
    if (err != ESP_OK) {
        return send_error_response(req, 500, "scan failed");
    }

    uint16_t count = 0;
    ESP_ERROR_CHECK(esp_wifi_scan_get_ap_num(&count));
    std::vector<wifi_ap_record_t> records(count);
    if (count > 0) {
        ESP_ERROR_CHECK(esp_wifi_scan_get_ap_records(&count, records.data()));
    }

    cJSON *root = cJSON_CreateObject();
    cJSON *networks = cJSON_CreateArray();
    for (uint16_t i = 0; i < count; ++i) {
        if (records[i].ssid[0] == '\0') {
            continue;
        }
        cJSON *item = cJSON_CreateObject();
        cJSON_AddStringToObject(item, "ssid", reinterpret_cast<const char *>(records[i].ssid));
        cJSON_AddNumberToObject(item, "rssi", records[i].rssi);
        cJSON_AddStringToObject(item, "auth", auth_mode_name(records[i].authmode));
        cJSON_AddItemToArray(networks, item);
    }
    cJSON_AddItemToObject(root, "networks", networks);
    err = send_json_response(req, root);
    cJSON_Delete(root);
    return err;
}

static esp_err_t networks_post_handler(httpd_req_t *req) {
    std::string body;
    if (read_request_body(req, &body) != ESP_OK) {
        return send_error_response(req, 400, "invalid request body");
    }

    cJSON *root = cJSON_Parse(body.c_str());
    if (root == nullptr) {
        return send_error_response(req, 400, "invalid json");
    }
    cJSON *ssid = cJSON_GetObjectItem(root, "ssid");
    cJSON *password = cJSON_GetObjectItem(root, "password");
    if (!cJSON_IsString(ssid) || std::strlen(ssid->valuestring) == 0 ||
        std::strlen(ssid->valuestring) > 32 ||
        (cJSON_IsString(password) && std::strlen(password->valuestring) > 64)) {
        cJSON_Delete(root);
        return send_error_response(req, 400, "invalid ssid or password");
    }

    StoredCredential credential;
    credential.ssid = ssid->valuestring;
    credential.password = cJSON_IsString(password) ? password->valuestring : "";
    cJSON_Delete(root);

    {
        ScopedLock lock;
        esp_err_t err = s_store.AddOrUpdate(credential, kMaxStoredNetworks);
        if (err != ESP_OK) {
            return send_error_response(req, 500, "failed to save credentials");
        }
        err = load_credentials_locked();
        if (err != ESP_OK) {
            return send_error_response(req, 500, "failed to refresh credentials");
        }
        s_last_error.clear();
        err = begin_portal_locked();
        if (err == ESP_OK) {
            err = attempt_connect_locked(find_credential_index_locked(credential.ssid), "new credential");
        }
        if (err != ESP_OK) {
            return send_error_response(req, 500, "failed to start connection");
        }
    }

    cJSON *response = cJSON_CreateObject();
    cJSON_AddBoolToObject(response, "ok", true);
    cJSON_AddStringToObject(response, "ssid", credential.ssid.c_str());
    esp_err_t err = send_json_response(req, response);
    cJSON_Delete(response);
    return err;
}

static esp_err_t networks_delete_handler(httpd_req_t *req) {
    std::string body;
    if (read_request_body(req, &body) != ESP_OK) {
        return send_error_response(req, 400, "invalid request body");
    }

    cJSON *root = cJSON_Parse(body.c_str());
    if (root == nullptr) {
        return send_error_response(req, 400, "invalid json");
    }
    cJSON *ssid = cJSON_GetObjectItem(root, "ssid");
    if (!cJSON_IsString(ssid) || std::strlen(ssid->valuestring) == 0) {
        cJSON_Delete(root);
        return send_error_response(req, 400, "missing ssid");
    }
    const std::string removed_ssid = ssid->valuestring;
    cJSON_Delete(root);

    {
        ScopedLock lock;
        esp_err_t err = s_store.Remove(removed_ssid);
        if (err != ESP_OK) {
            return send_error_response(req, 500, "failed to delete credentials");
        }
        err = load_credentials_locked();
        if (err != ESP_OK) {
            return send_error_response(req, 500, "failed to refresh credentials");
        }
        if (s_current_ssid == removed_ssid) {
            s_current_ssid.clear();
            s_active_credential_index = kInvalidCredentialIndex;
            s_sta_connected = false;
            s_ip_address.clear();
            s_last_error = "current network deleted";
            if (s_credentials.empty()) {
                err = begin_portal_locked();
            } else {
                err = begin_portal_locked();
                if (err == ESP_OK) {
                    err = attempt_connect_locked(0, "switch after delete");
                }
            }
            if (err != ESP_OK) {
                return send_error_response(req, 500, "failed to switch network");
            }
        }
    }

    cJSON *response = cJSON_CreateObject();
    cJSON_AddBoolToObject(response, "ok", true);
    esp_err_t err = send_json_response(req, response);
    cJSON_Delete(response);
    return err;
}

static esp_err_t redirect_404_handler(httpd_req_t *req, httpd_err_code_t err) {
    (void)err;
    httpd_resp_set_status(req, "303 See Other");
    httpd_resp_set_hdr(req, "Location", "/");
    return httpd_resp_send(req, "Redirecting to Wi-Fi portal", HTTPD_RESP_USE_STRLEN);
}

static esp_err_t start_webserver_locked() {
    if (s_httpd != nullptr) {
        return ESP_OK;
    }

    httpd_config_t config = HTTPD_DEFAULT_CONFIG();
    config.max_open_sockets = 7;
    config.lru_purge_enable = true;

    esp_err_t err = httpd_start(&s_httpd, &config);
    if (err != ESP_OK) {
        s_httpd = nullptr;
        return err;
    }

    const httpd_uri_t root = {"/", HTTP_GET, root_get_handler, nullptr};
    const httpd_uri_t state = {"/api/state", HTTP_GET, state_get_handler, nullptr};
    const httpd_uri_t scan = {"/api/scan", HTTP_GET, scan_get_handler, nullptr};
    const httpd_uri_t networks_post = {"/api/networks", HTTP_POST, networks_post_handler, nullptr};
    const httpd_uri_t networks_delete = {"/api/networks", HTTP_DELETE, networks_delete_handler, nullptr};

    httpd_register_uri_handler(s_httpd, &root);
    httpd_register_uri_handler(s_httpd, &state);
    httpd_register_uri_handler(s_httpd, &scan);
    httpd_register_uri_handler(s_httpd, &networks_post);
    httpd_register_uri_handler(s_httpd, &networks_delete);
    httpd_register_err_handler(s_httpd, HTTPD_404_NOT_FOUND, redirect_404_handler);
    return ESP_OK;
}

static void stop_webserver_locked() {
    if (s_httpd != nullptr) {
        httpd_stop(s_httpd);
        s_httpd = nullptr;
    }
}

static esp_err_t ensure_wifi_initialized_locked() {
    if (s_wifi_initialized) {
        return ESP_OK;
    }
    if (s_mutex == nullptr) {
        s_mutex = xSemaphoreCreateMutex();
        if (s_mutex == nullptr) {
            return ESP_ERR_NO_MEM;
        }
    }

    build_softap_ssid();
    s_sta_netif = esp_netif_create_default_wifi_sta();
    s_ap_netif = esp_netif_create_default_wifi_ap();

    wifi_init_config_t wifi_cfg = WIFI_INIT_CONFIG_DEFAULT();
    esp_err_t err = esp_wifi_init(&wifi_cfg);
    if (err != ESP_OK) {
        return err;
    }
    ESP_ERROR_CHECK(esp_wifi_set_storage(WIFI_STORAGE_RAM));
    ESP_ERROR_CHECK(esp_event_handler_register(WIFI_EVENT, ESP_EVENT_ANY_ID, &event_handler, nullptr));
    ESP_ERROR_CHECK(esp_event_handler_register(IP_EVENT, IP_EVENT_STA_GOT_IP, &event_handler, nullptr));
    s_wifi_initialized = true;
    return ESP_OK;
}

static esp_err_t ensure_wifi_started_locked() {
    if (s_wifi_started) {
        return ESP_OK;
    }
    esp_err_t err = esp_wifi_start();
    if (err == ESP_OK) {
        s_wifi_started = true;
    }
    return err;
}

static esp_err_t configure_access_point_locked() {
    wifi_config_t ap_cfg = {};
    std::strncpy(reinterpret_cast<char *>(ap_cfg.ap.ssid), s_ap_ssid, sizeof(ap_cfg.ap.ssid));
    std::strncpy(reinterpret_cast<char *>(ap_cfg.ap.password), s_ap_pwd, sizeof(ap_cfg.ap.password));
    ap_cfg.ap.ssid_len = std::strlen(s_ap_ssid);
    ap_cfg.ap.max_connection = 4;
    ap_cfg.ap.channel = 1;
    ap_cfg.ap.authmode = std::strlen(s_ap_pwd) == 0 ? WIFI_AUTH_OPEN : WIFI_AUTH_WPA2_PSK;
    esp_err_t err = esp_wifi_set_mode(WIFI_MODE_APSTA);
    if (err != ESP_OK) {
        return err;
    }
    err = esp_wifi_set_config(WIFI_IF_AP, &ap_cfg);
    if (err != ESP_OK) {
        return err;
    }
    return ensure_wifi_started_locked();
}

static esp_err_t begin_portal_locked() {
    esp_err_t err = ensure_wifi_initialized_locked();
    if (err != ESP_OK) {
        return err;
    }
    err = configure_access_point_locked();
    if (err != ESP_OK) {
        return err;
    }
    err = start_webserver_locked();
    if (err != ESP_OK) {
        return err;
    }
    s_portal_active = true;
    notify(WIFI_PROV_STATE_PROVISIONING, s_ap_ssid);
    return ESP_OK;
}

static esp_err_t attempt_connect_locked(size_t index, const char *reason) {
    if (index >= s_credentials.size()) {
        s_active_credential_index = kInvalidCredentialIndex;
        s_current_ssid.clear();
        s_last_error = reason ? reason : "no saved credentials";
        return begin_portal_locked();
    }

    esp_err_t err = ensure_wifi_initialized_locked();
    if (err != ESP_OK) {
        return err;
    }

    const StoredCredential &credential = s_credentials[index];
    wifi_config_t sta_cfg = {};
    std::strncpy(reinterpret_cast<char *>(sta_cfg.sta.ssid), credential.ssid.c_str(),
                 sizeof(sta_cfg.sta.ssid));
    std::strncpy(reinterpret_cast<char *>(sta_cfg.sta.password), credential.password.c_str(),
                 sizeof(sta_cfg.sta.password));
    sta_cfg.sta.scan_method = WIFI_ALL_CHANNEL_SCAN;
    sta_cfg.sta.sort_method = WIFI_CONNECT_AP_BY_SIGNAL;
    sta_cfg.sta.threshold.authmode = WIFI_AUTH_OPEN;

    err = esp_wifi_set_mode(s_portal_active ? WIFI_MODE_APSTA : WIFI_MODE_STA);
    if (err != ESP_OK) {
        return err;
    }
    err = esp_wifi_set_config(WIFI_IF_STA, &sta_cfg);
    if (err != ESP_OK) {
        return err;
    }
    err = ensure_wifi_started_locked();
    if (err != ESP_OK) {
        return err;
    }

    esp_wifi_disconnect();
    err = esp_wifi_connect();
    if (err != ESP_OK) {
        return err;
    }

    s_active_credential_index = index;
    s_current_ssid = credential.ssid;
    s_ip_address.clear();
    s_sta_connected = false;
    s_reconnect_attempts = 0;
    s_last_error = reason ? reason : "connecting";
    notify(WIFI_PROV_STATE_CONNECTING, s_current_ssid.c_str());
    return ESP_OK;
}

static void switch_to_next_network_locked(const char *reason) {
    if (s_credentials.empty()) {
        s_last_error = reason ? reason : "no saved credentials";
        begin_portal_locked();
        return;
    }

    size_t next_index = (s_active_credential_index == kInvalidCredentialIndex)
                            ? 0
                            : s_active_credential_index + 1;
    if (next_index >= s_credentials.size()) {
        s_last_error = reason ? reason : "all saved networks failed";
        begin_portal_locked();
        return;
    }

    s_last_error = reason ? reason : "trying next network";
    attempt_connect_locked(next_index, s_last_error.c_str());
}

static void handle_sta_got_ip_locked(const ip_event_got_ip_t *evt) {
    char ip_buf[32] = {0};
    std::snprintf(ip_buf, sizeof(ip_buf), IPSTR, IP2STR(&evt->ip_info.ip));
    s_ip_address = ip_buf;
    s_sta_connected = true;
    s_reconnect_attempts = 0;
    s_last_error.clear();
    if (s_portal_active) {
        stop_webserver_locked();
        s_portal_active = false;
        esp_wifi_set_mode(WIFI_MODE_STA);
    }
    notify(WIFI_PROV_STATE_CONNECTED, s_ip_address.c_str());
}

static void handle_sta_disconnected_locked(const wifi_event_sta_disconnected_t *evt) {
    const bool was_connected = s_sta_connected;
    s_sta_connected = false;
    s_ip_address.clear();

    char reason[48] = {0};
    std::snprintf(reason, sizeof(reason), "disconnect reason=%d", evt ? evt->reason : -1);
    s_last_error = reason;

    if (was_connected && s_active_credential_index != kInvalidCredentialIndex &&
        s_reconnect_attempts < kReconnectRetryLimit) {
        ++s_reconnect_attempts;
        notify(WIFI_PROV_STATE_CONNECTING, s_current_ssid.c_str());
        esp_wifi_connect();
        return;
    }

    s_reconnect_attempts = 0;
    switch_to_next_network_locked(reason);
}

static void event_handler(void *arg, esp_event_base_t base,
                          int32_t id, void *data) {
    (void)arg;
    ScopedLock lock;
    if (base == WIFI_EVENT && id == WIFI_EVENT_STA_DISCONNECTED) {
        handle_sta_disconnected_locked(static_cast<const wifi_event_sta_disconnected_t *>(data));
    } else if (base == IP_EVENT && id == IP_EVENT_STA_GOT_IP) {
        handle_sta_got_ip_locked(static_cast<const ip_event_got_ip_t *>(data));
    }
}

}  // namespace

esp_err_t wifi_provision_start(wifi_prov_state_cb_t cb) {
    s_state_cb = cb;

    if (s_mutex == nullptr) {
        s_mutex = xSemaphoreCreateMutex();
        if (s_mutex == nullptr) {
            return ESP_ERR_NO_MEM;
        }
    }

    ScopedLock lock;
    esp_err_t err = ensure_wifi_initialized_locked();
    if (err != ESP_OK) {
        return err;
    }

    err = load_credentials_locked();
    if (err != ESP_OK) {
        return err;
    }

    if (s_credentials.empty()) {
        return begin_portal_locked();
    }
    s_portal_active = false;
    return attempt_connect_locked(0, "boot connect");
}

esp_err_t wifi_provision_reset(void) {
    ScopedLock lock;
    esp_err_t err = s_store.Clear();
    if (err != ESP_OK) {
        return err;
    }
    s_credentials.clear();
    s_active_credential_index = kInvalidCredentialIndex;
    s_current_ssid.clear();
    s_ip_address.clear();
    s_last_error.clear();
    s_sta_connected = false;
    if (s_wifi_started) {
        esp_wifi_disconnect();
    }
    return begin_portal_locked();
}

const char *wifi_provision_get_softap_ssid(void) {
    if (s_ap_ssid[0] == '\0') {
        build_softap_ssid();
    }
    return s_ap_ssid;
}

const char *wifi_provision_get_softap_password(void) {
    return s_ap_pwd;
}
