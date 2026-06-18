#include "app/application.h"

#include <cstdio>
#include <cstring>

#include "audio/wav_asset_registry.h"
#include "audio/wake_word_catalog.h"
#include "cJSON.h"
#include "driver/gpio.h"
#include "esp_system.h"
#include "esp_log.h"
#include "esp_timer.h"
#include "freertos/FreeRTOS.h"
#include "freertos/queue.h"
#include "freertos/task.h"
#include "pinout.h"

namespace edge_volly {

static const char *TAG = "application";

Application::Application(IStatusDisplay &display,
                         ISpeaker &speaker,
                         IServoController &servo,
                         INetworkManager &network,
                         std::unique_ptr<Protocol> protocol,
                         McpServer &mcp_server)
    : display_(display),
      speaker_(speaker),
      servo_(servo),
      network_(network),
      protocol_(std::move(protocol)),
      mcp_server_(mcp_server) {
    if (protocol_) {
        audio_uplink_ = std::make_unique<AudioUplinkPipeline>(*protocol_);
        audio_downlink_ = std::make_unique<AudioDownlinkPipeline>();
        wake_service_ = std::make_unique<WakeService>();
    }
}

void Application::TriggerWakeForTest(const std::string &wake_text) {
    const auto *candidate = FindWakeCandidateById(wake_config_.lang, wake_config_.candidate_id);
    PostWakeDetected(wake_text.empty() ? std::string(candidate ? candidate->display : "wake") : wake_text);
}

void Application::TriggerStopForTest(const std::string &reason) {
    PostStopListening(reason);
}

esp_err_t Application::Start() {
    esp_err_t err = EnsureAppTaskStarted();
    if (err != ESP_OK) {
        ESP_LOGE(TAG, "failed to start app task: %s", esp_err_to_name(err));
        return err;
    }
    err = EnsureStatusTaskStarted();
    if (err != ESP_OK) {
        ESP_LOGE(TAG, "failed to start status task: %s", esp_err_to_name(err));
        return err;
    }
    err = EnsureToolTaskStarted();
    if (err != ESP_OK) {
        ESP_LOGE(TAG, "failed to start tool task: %s", esp_err_to_name(err));
        return err;
    }
    if (audio_uplink_) {
        err = audio_uplink_->Start();
        if (err != ESP_OK) {
            ESP_LOGE(TAG, "failed to start audio uplink: %s", esp_err_to_name(err));
            return err;
        }
    }
    // Start the shared speaker output scheduler (must be before any PlayBeep/PlayWav call)
    err = speaker_output_.Start();
    if (err != ESP_OK) {
        ESP_LOGE(TAG, "failed to start speaker output: %s", esp_err_to_name(err));
        return err;
    }
    if (audio_downlink_) {
        err = audio_downlink_->Start(&speaker_output_);
        if (err != ESP_OK) {
            ESP_LOGE(TAG, "failed to start audio downlink: %s", esp_err_to_name(err));
            return err;
        }
        audio_downlink_->SetPlaybackFinishedCallback([this]() {
            if (app_event_queue_ == nullptr) return;
            AppEvent event{};
            event.type = AppEventType::kPlaybackFinished;
            xQueueSend(static_cast<QueueHandle_t>(app_event_queue_), &event, 0);
        });
    }
    err = LoadWakeConfigFromNvs(&wake_config_);
    if (err != ESP_OK) {
        ESP_LOGW(TAG, "load wake config failed: %s, using default",
                 esp_err_to_name(err));
        wake_config_ = WakeConfig{};
    }
    if (const auto *candidate = FindWakeCandidateById(wake_config_.lang, wake_config_.candidate_id)) {
        ESP_LOGI(TAG, "wake config loaded lang=%s id=%u command=%s display=%s",
                 wake_config_.lang == WakeLang::kEn ? "en" : "zh",
                 static_cast<unsigned>(wake_config_.candidate_id),
                 candidate->phrase,
                 candidate->display);
    } else {
        ESP_LOGW(TAG, "wake config loaded but candidate missing lang=%s id=%u",
                 wake_config_.lang == WakeLang::kEn ? "en" : "zh",
                 static_cast<unsigned>(wake_config_.candidate_id));
    }
    if (audio_uplink_ && wake_service_) {
        audio_uplink_->SetWakeFeedCallback([this](const int16_t *samples, size_t count) {
            if (wake_service_) {
                wake_service_->FeedPcm(samples, count);
            }
        });
        err = wake_service_->Start(wake_config_, [this](const std::string &wake_text) {
            PostWakeDetected(wake_text);
        });
        if (err != ESP_OK) {
            ESP_LOGW(TAG, "wake service disabled: %s", esp_err_to_name(err));
        } else {
            wake_service_->SetLocalCommandCallback([this](int cmd_id, const std::string &display) {
                ESP_LOGI(TAG, "local command cmd_id=%d display=%s", cmd_id, display.c_str());
                if (cmd_id == WakeService::kCmdIdStop && app_event_queue_ != nullptr) {
                    AppEvent event{};
                    event.type = AppEventType::kLocalStop;
                    std::snprintf(event.payload, sizeof(event.payload), "%s", display.c_str());
                    xQueueSend(static_cast<QueueHandle_t>(app_event_queue_), &event, 0);
                }
            });
        }
    }
    UpdateState(DeviceState::kBooting);
    err = servo_.CenterAll();
    if (err != ESP_OK) {
        ESP_LOGE(TAG, "failed to center servos: %s", esp_err_to_name(err));
        return err;
    }
    err = speaker_output_.PlayBeep();
    if (err != ESP_OK) {
        ESP_LOGE(TAG, "failed to play boot beep: %s", esp_err_to_name(err));
        return err;
    }
    InitBootButton();

    if (protocol_) {
        protocol_->OnConnected([this]() { PostProtocolConnected(); });
        protocol_->OnDisconnected([this]() { PostProtocolDisconnected(); });
        protocol_->OnNetworkError([this](const std::string &message) { PostProtocolError(message); });
        protocol_->OnIncomingJson([this](const std::string &payload) { PostIncomingJson(payload); });
        protocol_->OnIncomingAudio([this](const uint8_t *data, size_t len) {
            if (audio_downlink_ && session_alive_) {
                audio_downlink_->FeedOpusFrame(data, len);
            }
        });
    }

    mcp_server_.SetToolCallHandler([this](const std::string &tool_name,
                                          const cJSON *arguments,
                                          std::string *result,
                                          std::string *error) {
        if (tool_request_queue_ == nullptr || tool_response_queue_ == nullptr) {
            *error = "tool executor unavailable";
            return false;
        }

        ToolExecutionRequest request{};
        std::snprintf(request.tool_name, sizeof(request.tool_name), "%s", tool_name.c_str());

        if (arguments != nullptr) {
            char *arguments_json = cJSON_PrintUnformatted(arguments);
            if (arguments_json != nullptr) {
                std::snprintf(request.arguments_json, sizeof(request.arguments_json), "%s", arguments_json);
                cJSON_free(arguments_json);
            }
        }

        if (xQueueSend(static_cast<QueueHandle_t>(tool_request_queue_), &request, portMAX_DELAY) != pdTRUE) {
            *error = "failed to queue tool request";
            return false;
        }

        ToolExecutionRequest response{};
        if (xQueueReceive(static_cast<QueueHandle_t>(tool_response_queue_), &response, portMAX_DELAY) != pdTRUE) {
            *error = "failed to receive tool response";
            return false;
        }

        if (response.error_text[0] != '\0') {
            *error = response.error_text;
            return false;
        }
        *result = response.response_json;
        return true;
    });

    return network_.Start([this](const NetworkStatus &status) { PostNetworkStatus(status); });
}

void Application::StatusDisplayTask(void *arg) {
    auto *self = static_cast<Application *>(arg);
    if (self == nullptr || self->status_queue_ == nullptr) {
        vTaskDelete(nullptr);
        return;
    }

    QueueHandle_t queue = static_cast<QueueHandle_t>(self->status_queue_);
    StatusMessage message{};
    while (true) {
        if (xQueueReceive(queue, &message, portMAX_DELAY) == pdTRUE) {
            self->display_.ShowStatus(message.detail);
            ESP_LOGI(TAG, "state=%s detail=%s", DeviceStateName(message.state), message.detail);
        }
    }
}

esp_err_t Application::EnsureStatusTaskStarted() {
    if (status_queue_ == nullptr) {
        QueueHandle_t queue = xQueueCreate(4, sizeof(StatusMessage));
        if (queue == nullptr) {
            return ESP_ERR_NO_MEM;
        }
        status_queue_ = queue;
    }
    if (status_task_handle_ == nullptr) {
        TaskHandle_t task_handle = nullptr;
        BaseType_t ok = xTaskCreate(
            &Application::StatusDisplayTask,
            "display_output",
            4096,
            this,
            tskIDLE_PRIORITY + 1,
            &task_handle);
        if (ok != pdPASS) {
            return ESP_ERR_NO_MEM;
        }
        status_task_handle_ = task_handle;
    }
    return ESP_OK;
}

void Application::AppEventTask(void *arg) {
    auto *self = static_cast<Application *>(arg);
    if (self == nullptr || self->app_event_queue_ == nullptr) {
        vTaskDelete(nullptr);
        return;
    }

    QueueHandle_t queue = static_cast<QueueHandle_t>(self->app_event_queue_);
    AppEvent event{};
    while (true) {
        if (xQueueReceive(queue, &event, pdMS_TO_TICKS(200)) != pdTRUE) {
            self->ProcessSessionTimers();
            continue;
        }

        switch (event.type) {
            case AppEventType::kNetworkStatus: {
                NetworkStatus status;
                status.state = event.network_state;
                status.detail = event.payload;
                self->HandleNetworkStatus(status);
                break;
            }
            case AppEventType::kProtocolConnected:
                self->HandleProtocolConnected();
                break;
            case AppEventType::kProtocolDisconnected:
                self->HandleProtocolDisconnected();
                break;
            case AppEventType::kProtocolError:
                self->HandleProtocolError(event.payload);
                break;
            case AppEventType::kIncomingJson:
                self->HandleIncomingJson(event.payload);
                break;
            case AppEventType::kWakeDetected:
                self->HandleWakeDetected(event.payload);
                break;
            case AppEventType::kStopListening:
                self->HandleStopListening(event.payload);
                break;
            case AppEventType::kLocalStop:
                self->HandleLocalStop();
                break;
            case AppEventType::kPlaybackFinished:
                self->HandlePlaybackFinished();
                break;
            case AppEventType::kButtonToggle:
                self->HandleButtonToggle();
                break;
        }
        self->ProcessSessionTimers();
    }
}

esp_err_t Application::EnsureAppTaskStarted() {
    if (app_event_queue_ == nullptr) {
        QueueHandle_t queue = xQueueCreate(8, sizeof(AppEvent));
        if (queue == nullptr) {
            return ESP_ERR_NO_MEM;
        }
        app_event_queue_ = queue;
    }
    if (app_task_handle_ == nullptr) {
        TaskHandle_t task_handle = nullptr;
        BaseType_t ok = xTaskCreate(
            &Application::AppEventTask,
            "control_dispatch",
            6144,
            this,
            tskIDLE_PRIORITY + 2,
            &task_handle);
        if (ok != pdPASS) {
            return ESP_ERR_NO_MEM;
        }
        app_task_handle_ = task_handle;
    }
    return ESP_OK;
}

void Application::ToolExecutionTask(void *arg) {
    auto *self = static_cast<Application *>(arg);
    if (self == nullptr || self->tool_request_queue_ == nullptr || self->tool_response_queue_ == nullptr) {
        vTaskDelete(nullptr);
        return;
    }

    QueueHandle_t request_queue = static_cast<QueueHandle_t>(self->tool_request_queue_);
    QueueHandle_t response_queue = static_cast<QueueHandle_t>(self->tool_response_queue_);

    ToolExecutionRequest request{};
    while (true) {
        if (xQueueReceive(request_queue, &request, portMAX_DELAY) != pdTRUE) {
            continue;
        }

        ToolExecutionRequest response{};
        cJSON *arguments = request.arguments_json[0] != '\0'
                               ? cJSON_Parse(request.arguments_json)
                               : cJSON_CreateObject();

        if (arguments == nullptr) {
            std::snprintf(response.error_text, sizeof(response.error_text), "%s", "invalid tool arguments");
            xQueueSend(response_queue, &response, portMAX_DELAY);
            continue;
        }

        std::string result;
        esp_err_t err = ESP_FAIL;
        if (strcmp(request.tool_name, "servo.set_angle") == 0) {
            int servo_id = 0;
            int angle = 0;
            std::string parse_error;
            if (!McpServer::ReadRequiredInt(arguments, "servo", 1, 2, &servo_id, &parse_error) ||
                !McpServer::ReadRequiredInt(arguments, "angle", 0, 180, &angle, &parse_error)) {
                std::snprintf(response.error_text, sizeof(response.error_text), "%s", parse_error.c_str());
            } else {
                err = self->servo_.SetAngle(servo_id - 1, static_cast<float>(angle));
                if (err == ESP_OK) {
                    result = "{\"content\":[{\"type\":\"text\",\"text\":\"servo " +
                             std::to_string(servo_id) + " set to " + std::to_string(angle) +
                             "\"}],\"isError\":false}";
                }
            }
        } else if (strcmp(request.tool_name, "speaker.play_beep") == 0) {
            err = self->speaker_output_.PlayBeep();
            if (err == ESP_OK) {
                result = "{\"content\":[{\"type\":\"text\",\"text\":\"beep played\"}],\"isError\":false}";
            }
        } else if (strcmp(request.tool_name, "display.show_status") == 0) {
            std::string text;
            std::string parse_error;
            if (!McpServer::ReadRequiredString(arguments, "text", &text, &parse_error)) {
                std::snprintf(response.error_text, sizeof(response.error_text), "%s", parse_error.c_str());
            } else {
                self->EnqueueStatus(DeviceState::kReady, text);
                result = "{\"content\":[{\"type\":\"text\",\"text\":\"display updated\"}],\"isError\":false}";
                err = ESP_OK;
            }
        } else if (strcmp(request.tool_name, "speaker.play_wav_asset") == 0) {
            std::string name;
            std::string parse_error;
            if (!McpServer::ReadRequiredString(arguments, "name", &name, &parse_error)) {
                std::snprintf(response.error_text, sizeof(response.error_text), "%s", parse_error.c_str());
            } else {
                const uint8_t *wav_data = nullptr;
                size_t wav_size = 0;
                if (!FindEmbeddedWavAsset(name, &wav_data, &wav_size) || wav_data == nullptr || wav_size == 0) {
                    std::snprintf(response.error_text, sizeof(response.error_text), "unknown wav asset");
                } else {
                    err = self->speaker_output_.PlayWav(wav_data, wav_size);
                    if (err == ESP_OK) {
                        result = "{\"content\":[{\"type\":\"text\",\"text\":\"wav asset played: " + name +
                                 "\"}],\"isError\":false}";
                    }
                }
            }
        } else if (strcmp(request.tool_name, "voice.wake_start") == 0) {
            std::string text;
            if (arguments != nullptr) {
                const cJSON *v = cJSON_GetObjectItem(arguments, "text");
                if (cJSON_IsString(v)) text = v->valuestring;
            }
            self->TriggerWakeForTest(text);
            result = "{\"content\":[{\"type\":\"text\",\"text\":\"wake start triggered\"}],\"isError\":false}";
            err = ESP_OK;
        } else if (strcmp(request.tool_name, "voice.stop") == 0) {
            std::string reason = "tool stop";
            if (arguments != nullptr) {
                const cJSON *v = cJSON_GetObjectItem(arguments, "reason");
                if (cJSON_IsString(v)) reason = v->valuestring;
            }
            self->PostStopListening(reason);
            result = "{\"content\":[{\"type\":\"text\",\"text\":\"voice stop triggered\"}],\"isError\":false}";
            err = ESP_OK;
        } else if (strcmp(request.tool_name, "servo.register_motion") == 0) {
            const cJSON *name_item = cJSON_GetObjectItem(arguments, "name");
            const cJSON *kf_array = cJSON_GetObjectItem(arguments, "keyframes");
            if (!cJSON_IsString(name_item) || !cJSON_IsArray(kf_array)) {
                std::snprintf(response.error_text, sizeof(response.error_text),
                              "missing name or keyframes");
            } else {
                MotionSequence motion;
                motion.name = name_item->valuestring;
                int kf_count = cJSON_GetArraySize(kf_array);
                for (int i = 0; i < kf_count; ++i) {
                    const cJSON *kf_item = cJSON_GetArrayItem(kf_array, i);
                    Keyframe kf;
                    const cJSON *delay = cJSON_GetObjectItem(kf_item, "delay_ms");
                    kf.delay_ms = cJSON_IsNumber(delay) ? (uint32_t)delay->valueint : 0;
                    const cJSON *targets = cJSON_GetObjectItem(kf_item, "targets");
                    if (cJSON_IsArray(targets)) {
                        int t_count = cJSON_GetArraySize(targets);
                        for (int j = 0; j < t_count; ++j) {
                            const cJSON *t = cJSON_GetArrayItem(targets, j);
                            const cJSON *sid = cJSON_GetObjectItem(t, "servo");
                            const cJSON *ang = cJSON_GetObjectItem(t, "angle");
                            if (!cJSON_IsNumber(sid) || !cJSON_IsNumber(ang)) continue;
                            ServoTarget target;
                            target.servo_id = sid->valueint - 1;
                            target.angle_deg = (float)ang->valuedouble;
                            kf.targets.push_back(target);
                        }
                    }
                    motion.keyframes.push_back(std::move(kf));
                }
                err = self->servo_.RegisterMotion(motion);
                if (err == ESP_OK) {
                    result = "{\"content\":[{\"type\":\"text\",\"text\":\"motion '" +
                             motion.name + "' registered\"}],\"isError\":false}";
                }
            }
        } else if (strcmp(request.tool_name, "servo.play_motion") == 0) {
            std::string name;
            std::string parse_error;
            if (!McpServer::ReadRequiredString(arguments, "name", &name, &parse_error)) {
                std::snprintf(response.error_text, sizeof(response.error_text), "%s", parse_error.c_str());
            } else {
                err = self->servo_.PlayMotion(name);
                if (err == ESP_OK) {
                    result = "{\"content\":[{\"type\":\"text\",\"text\":\"playing motion '" +
                             name + "'\"}],\"isError\":false}";
                } else if (err == ESP_ERR_NOT_FOUND) {
                    std::snprintf(response.error_text, sizeof(response.error_text),
                                  "motion '%s' not found", name.c_str());
                    err = ESP_FAIL;
                }
            }
        } else {
            std::snprintf(response.error_text, sizeof(response.error_text), "%s", "unknown tool");
        }

        if (response.error_text[0] == '\0' && err != ESP_OK) {
            std::snprintf(response.error_text, sizeof(response.error_text), "%s", "tool execution failed");
        } else if (response.error_text[0] == '\0') {
            std::snprintf(response.response_json, sizeof(response.response_json), "%s", result.c_str());
        }

        cJSON_Delete(arguments);
        xQueueSend(response_queue, &response, portMAX_DELAY);
    }
}

esp_err_t Application::EnsureToolTaskStarted() {
    if (tool_request_queue_ == nullptr) {
        QueueHandle_t queue = xQueueCreate(4, sizeof(ToolExecutionRequest));
        if (queue == nullptr) {
            return ESP_ERR_NO_MEM;
        }
        tool_request_queue_ = queue;
    }
    if (tool_response_queue_ == nullptr) {
        QueueHandle_t queue = xQueueCreate(4, sizeof(ToolExecutionRequest));
        if (queue == nullptr) {
            return ESP_ERR_NO_MEM;
        }
        tool_response_queue_ = queue;
    }
    if (tool_task_handle_ == nullptr) {
        TaskHandle_t task_handle = nullptr;
        BaseType_t ok = xTaskCreate(
            &Application::ToolExecutionTask,
            "tool_executor",
            6144,
            this,
            tskIDLE_PRIORITY + 1,
            &task_handle);
        if (ok != pdPASS) {
            return ESP_ERR_NO_MEM;
        }
        tool_task_handle_ = task_handle;
    }
    return ESP_OK;
}

void Application::PostNetworkStatus(const NetworkStatus &status) {
    if (app_event_queue_ == nullptr) {
        return;
    }
    AppEvent event{};
    event.type = AppEventType::kNetworkStatus;
    event.network_state = status.state;
    std::snprintf(event.payload, sizeof(event.payload), "%s", status.detail.c_str());
    xQueueSend(static_cast<QueueHandle_t>(app_event_queue_), &event, 0);
}

void Application::PostProtocolConnected() {
    if (app_event_queue_ == nullptr) {
        return;
    }
    AppEvent event{};
    event.type = AppEventType::kProtocolConnected;
    xQueueSend(static_cast<QueueHandle_t>(app_event_queue_), &event, 0);
}

void Application::PostProtocolDisconnected() {
    if (app_event_queue_ == nullptr) {
        return;
    }
    AppEvent event{};
    event.type = AppEventType::kProtocolDisconnected;
    xQueueSend(static_cast<QueueHandle_t>(app_event_queue_), &event, 0);
}

void Application::PostProtocolError(const std::string &message) {
    if (app_event_queue_ == nullptr) {
        return;
    }
    AppEvent event{};
    event.type = AppEventType::kProtocolError;
    std::snprintf(event.payload, sizeof(event.payload), "%s", message.c_str());
    xQueueSend(static_cast<QueueHandle_t>(app_event_queue_), &event, 0);
}

void Application::PostIncomingJson(const std::string &payload) {
    if (app_event_queue_ == nullptr) {
        return;
    }
    AppEvent event{};
    event.type = AppEventType::kIncomingJson;
    std::snprintf(event.payload, sizeof(event.payload), "%s", payload.c_str());
    xQueueSend(static_cast<QueueHandle_t>(app_event_queue_), &event, 0);
}

void Application::PostWakeDetected(const std::string &wake_text) {
    if (app_event_queue_ == nullptr) {
        return;
    }
    AppEvent event{};
    event.type = AppEventType::kWakeDetected;
    std::snprintf(event.payload, sizeof(event.payload), "%s", wake_text.c_str());
    xQueueSend(static_cast<QueueHandle_t>(app_event_queue_), &event, 0);
}

void Application::PostStopListening(const std::string &reason) {
    if (app_event_queue_ == nullptr) {
        return;
    }
    AppEvent event{};
    event.type = AppEventType::kStopListening;
    std::snprintf(event.payload, sizeof(event.payload), "%s", reason.c_str());
    xQueueSend(static_cast<QueueHandle_t>(app_event_queue_), &event, 0);
}

void Application::PostButtonToggle() {
    if (app_event_queue_ == nullptr) {
        return;
    }
    AppEvent event{};
    event.type = AppEventType::kButtonToggle;
    xQueueSend(static_cast<QueueHandle_t>(app_event_queue_), &event, 0);
}

void Application::EnqueueStatus(DeviceState state, const std::string &detail) {
    if (status_queue_ == nullptr) {
        return;
    }

    StatusMessage message{};
    message.state = state;
    const std::string line = detail.empty() ? std::string(DeviceStateName(state)) : detail;
    std::snprintf(message.detail, sizeof(message.detail), "%s", line.c_str());
    QueueHandle_t queue = static_cast<QueueHandle_t>(status_queue_);
    if (uxQueueSpacesAvailable(queue) == 0) {
        StatusMessage dropped{};
        xQueueReceive(queue, &dropped, 0);
    }
    xQueueSend(queue, &message, 0);
}

void Application::HandleNetworkStatus(const NetworkStatus &status) {
    switch (status.state) {
        case NetworkState::kProvisioning: {
            char line[64];
            std::snprintf(line, sizeof(line), "AP:%s", status.detail.empty() ? "?" : status.detail.c_str());
            UpdateState(DeviceState::kProvisioning, line);
            ESP_LOGI(TAG, "provisioning password=%s", network_.ProvisioningPassword());
            break;
        }
        case NetworkState::kConnecting:
            UpdateState(DeviceState::kConnectingWifi);
            break;
        case NetworkState::kConnected:
            UpdateState(DeviceState::kWifiConnected,
                        status.detail.empty()
                            ? std::string(DeviceStateName(DeviceState::kWifiConnected))
                            : std::string("IP:") + status.detail);
            if (protocol_ && !protocol_started_) {
                protocol_started_ = true;
                UpdateState(DeviceState::kConnectingServer);
                if (!protocol_->Start()) {
                    protocol_started_ = false;
                    ESP_LOGW(TAG, "protocol start failed, keeping current state");
                }
            }
            break;
        case NetworkState::kFailed:
            UpdateState(DeviceState::kError, "WIFI FAIL");
            break;
        case NetworkState::kIdle:
        default:
            break;
    }
}

void Application::HandleProtocolConnected() {
    if (wake_pending_) {
        const auto *candidate = FindWakeCandidateById(wake_config_.lang, wake_config_.candidate_id);
        const std::string wake_text = candidate ? candidate->display : "wake";
        StartListeningSession(wake_text);
        return;
    }
    if (wake_service_ && wake_service_->IsReady()) {
        wake_service_->SetEnabled(true);
    }
    UpdateState(DeviceState::kIdle, "SERVER OK");
}

void Application::HandleProtocolDisconnected() {
    if (audio_uplink_) {
        audio_uplink_->SetStreamingEnabled(false);
    }
    if (audio_downlink_) {
        audio_downlink_->SetPlaybackEnabled(false);
    }
    wake_pending_ = false;
    streaming_session_active_ = false;
    session_alive_ = false;
    listening_started_ms_ = 0;
    session_started_ms_ = 0;
    if (wake_service_ && wake_service_->IsReady()) {
        wake_service_->SetEnabled(true);
    }
    UpdateState(DeviceState::kWifiConnected, "SERVER OFF");
}

void Application::HandleProtocolError(const std::string &message) {
    if (audio_uplink_) {
        audio_uplink_->SetStreamingEnabled(false);
    }
    if (audio_downlink_) {
        audio_downlink_->SetPlaybackEnabled(false);
    }
    wake_pending_ = false;
    streaming_session_active_ = false;
    session_alive_ = false;
    listening_started_ms_ = 0;
    session_started_ms_ = 0;
    if (wake_service_ && wake_service_->IsReady()) {
        wake_service_->SetEnabled(true);
    }
    ESP_LOGW(TAG, "protocol error: %s", message.c_str());
    UpdateState(DeviceState::kError, "SERVER ERR");
}

void Application::HandleIncomingJson(const std::string &payload) {
    cJSON *root = cJSON_Parse(payload.c_str());
    if (root == nullptr) {
        ESP_LOGW(TAG, "invalid server json: %s", payload.c_str());
        return;
    }

    cJSON *type = cJSON_GetObjectItem(root, "type");
    if (!cJSON_IsString(type)) {
        cJSON_Delete(root);
        return;
    }

    const std::string message_type = type->valuestring;
    if (message_type == "mcp") {
        cJSON *inner = cJSON_GetObjectItem(root, "payload");
        if (inner != nullptr) {
            char *inner_json = cJSON_PrintUnformatted(inner);
            if (inner_json != nullptr) {
                HandleIncomingMcp(inner_json);
                cJSON_free(inner_json);
            }
        }
    } else if (message_type == "tts") {
        if (!session_alive_) {
            ESP_LOGW(TAG, "tts message ignored: no active session");
            cJSON_Delete(root);
            return;
        }
        cJSON *state = cJSON_GetObjectItem(root, "state");
        cJSON *text = cJSON_GetObjectItem(root, "text");
        if (cJSON_IsString(state) && std::string(state->valuestring) == "start") {
            // 云端开始 TTS 播放 → 停止推流、启动音频下行播放
            if (audio_uplink_) {
                audio_uplink_->SetStreamingEnabled(false);
            }
            if (audio_downlink_) {
                audio_downlink_->SetPlaybackEnabled(true);
            }
            streaming_session_active_ = false;
            listening_started_ms_ = 0;
            UpdateState(DeviceState::kSpeaking, "TTS START");
            ESP_LOGI(TAG, "tts start, streaming paused, playback enabled");
        } else if (cJSON_IsString(state) && std::string(state->valuestring) == "stop") {
            // 云端 TTS 播完 → 入队 EOS sentinel，等 decoder 播完所有帧后再回调
            if (audio_downlink_) {
                audio_downlink_->EnqueueEndOfStream();
            }
            ESP_LOGI(TAG, "tts stop, EOS sentinel enqueued, waiting for decoder to finish");
        } else if (cJSON_IsString(state) && std::string(state->valuestring) == "sentence_start" &&
                   cJSON_IsString(text)) {
            ESP_LOGI(TAG, "tts sentence: %s", text->valuestring);
            UpdateState(state_ == DeviceState::kSpeaking ? DeviceState::kSpeaking : state_,
                        text->valuestring);
        }
    } else if (message_type == "listen") {
        cJSON *state = cJSON_GetObjectItem(root, "state");
        if (cJSON_IsString(state) && std::string(state->valuestring) == "stop") {
            // 云端 VAD 检测到用户说完 → 停止推流但保持会话（等待 stt/tts）
            ESP_LOGI(TAG, "server listen stop (VAD endpoint), pausing stream");
            PauseStreaming("SERVER VAD STOP");
        }
    } else if (message_type == "stt") {
        // 云端语音识别结果
        cJSON *text = cJSON_GetObjectItem(root, "text");
        const char *stt_text = cJSON_IsString(text) ? text->valuestring : "(empty)";
        ESP_LOGI(TAG, "stt result: %s", stt_text);
        UpdateState(state_, std::string("STT: ") + stt_text);
    } else if (message_type == "alert") {
        cJSON *message = cJSON_GetObjectItem(root, "message");
        if (cJSON_IsString(message)) {
            UpdateState(DeviceState::kError, message->valuestring);
        }
    } else if (message_type == "system") {
        cJSON *command = cJSON_GetObjectItem(root, "command");
        if (cJSON_IsString(command) && std::string(command->valuestring) == "reboot") {
            UpdateState(DeviceState::kError, "REBOOT");
            ESP_LOGW(TAG, "reboot command received from server");
            esp_restart();
        }
    } else if (message_type == "llm" || message_type == "custom") {
        ESP_LOGI(TAG, "server message type=%s payload=%s", message_type.c_str(), payload.c_str());
    } else {
        ESP_LOGI(TAG, "ignored server message type=%s", message_type.c_str());
    }

    cJSON_Delete(root);
}

void Application::HandleIncomingMcp(const std::string &payload) {
    if (!protocol_) {
        return;
    }
    mcp_server_.HandleMessage(payload, [this](const std::string &reply) {
        protocol_->SendMcpMessage(reply);
    });
}

void Application::HandleWakeDetected(const std::string &wake_text) {
    if (!protocol_) {
        return;
    }
    // 正在 Speaking → 打断当前回复，结束会话后重新开始
    if (state_ == DeviceState::kSpeaking || (session_alive_ && state_ != DeviceState::kIdle)) {
        ESP_LOGI(TAG, "wake detected during session (state=%s), aborting and restarting",
                 DeviceStateName(state_));
        EndSession("wake interrupt", true, AbortReason::kWakeWordDetected);
    }
    if (state_ == DeviceState::kListening && streaming_session_active_) {
        ESP_LOGI(TAG, "wake detected while already listening, ignoring");
        return;
    }

    ESP_LOGI(TAG, "wake detected text=%s state=%s channel_open=%d",
             wake_text.c_str(), DeviceStateName(state_),
             protocol_->IsAudioChannelOpened() ? 1 : 0);
    wake_pending_ = true;
    UpdateState(DeviceState::kConnectingServer, "WAKE");
    if (protocol_->IsAudioChannelOpened()) {
        StartListeningSession(wake_text);
        return;
    }
    if (!protocol_->OpenAudioChannel()) {
        wake_pending_ = false;
        UpdateState(DeviceState::kError, "WAKE OPEN FAIL");
    }
}

void Application::HandleStopListening(const std::string &reason) {
    ESP_LOGI(TAG, "stop listening reason=%s active=%d session=%d state=%s",
             reason.c_str(), streaming_session_active_ ? 1 : 0,
             session_alive_ ? 1 : 0, DeviceStateName(state_));

    // 如果 TTS 正在播放，等待音频播完再结束会话（让用户听到完整告别语）
    if (audio_downlink_ && audio_downlink_->IsPlaybackEnabled()) {
        ESP_LOGI(TAG, "audio playing, deferring stop until playback finishes");
        pending_stop_after_playback_ = true;
        if (audio_uplink_) {
            audio_uplink_->SetStreamingEnabled(false);
        }
        audio_downlink_->EnqueueEndOfStream();
        return;
    }

    EndSession(reason.c_str(), false, AbortReason::kNone);
}

void Application::HandleLocalStop() {
    ESP_LOGI(TAG, "local stop: ending session and disabling wake state=%s session=%d",
             DeviceStateName(state_), session_alive_ ? 1 : 0);
    if (session_alive_ || streaming_session_active_) {
        EndSession("local stop", true, AbortReason::kNone);
    }
    // Disable wake detection — device goes quiet until reboot or MCP trigger.
    if (wake_service_ && wake_service_->IsReady()) {
        wake_service_->SetEnabled(false);
    }
    UpdateState(DeviceState::kIdle, "STANDBY");
}

void Application::HandlePlaybackFinished() {
    if (pending_stop_after_playback_) {
        pending_stop_after_playback_ = false;
        ESP_LOGI(TAG, "playback finished after voice.stop, ending session");
        EndSession("tool stop", false, AbortReason::kNone);
        return;
    }
    ESP_LOGI(TAG, "playback finished, resuming listening for multi-turn");
    ResumeListening();
}

void Application::HandleButtonToggle() {
    ESP_LOGI(TAG, "button toggle state=%s session=%d",
             DeviceStateName(state_), session_alive_ ? 1 : 0);
    if (session_alive_) {
        // 会话中 → 结束会话，回到等待唤醒
        EndSession("BUTTON STOP", true, AbortReason::kNone);
    } else if (state_ == DeviceState::kIdle || state_ == DeviceState::kWifiConnected ||
               state_ == DeviceState::kError) {
        // 空闲 → 等同于语音唤醒
        const auto *candidate = FindWakeCandidateById(wake_config_.lang, wake_config_.candidate_id);
        PostWakeDetected(candidate ? candidate->display : "button");
    } else {
        ESP_LOGI(TAG, "button toggle ignored in state=%s", DeviceStateName(state_));
    }
}

// BOOT 按钮 (GPIO 0) — ISR + esp_timer 消抖
static esp_timer_handle_t s_btn_debounce_timer = nullptr;
static Application *s_btn_app = nullptr;

static void ButtonDebounceCallback(void *arg) {
    // 消抖后读引脚确认仍然按下（低电平有效）
    if (gpio_get_level(static_cast<gpio_num_t>(PIN_USER_BUTTON)) == 0 && s_btn_app != nullptr) {
        s_btn_app->PostButtonToggle();
    }
}

static void IRAM_ATTR ButtonIsrHandler(void *arg) {
    if (s_btn_debounce_timer != nullptr) {
        esp_timer_stop(s_btn_debounce_timer);
        esp_timer_start_once(s_btn_debounce_timer, 200 * 1000);  // 200ms 消抖
    }
}

void Application::InitBootButton() {
    s_btn_app = this;

    esp_timer_create_args_t timer_args = {};
    timer_args.callback = ButtonDebounceCallback;
    timer_args.name = "btn_debounce";
    ESP_ERROR_CHECK(esp_timer_create(&timer_args, &s_btn_debounce_timer));

    gpio_config_t io_conf = {};
    io_conf.pin_bit_mask = 1ULL << PIN_USER_BUTTON;
    io_conf.mode = GPIO_MODE_INPUT;
    io_conf.pull_up_en = GPIO_PULLUP_ENABLE;
    io_conf.pull_down_en = GPIO_PULLDOWN_DISABLE;
    io_conf.intr_type = GPIO_INTR_NEGEDGE;
    ESP_ERROR_CHECK(gpio_config(&io_conf));

    ESP_ERROR_CHECK(gpio_install_isr_service(0));
    ESP_ERROR_CHECK(gpio_isr_handler_add(static_cast<gpio_num_t>(PIN_USER_BUTTON),
                                         ButtonIsrHandler, nullptr));
    ESP_LOGI(TAG, "boot button (GPIO %d) initialized as wake/stop toggle", PIN_USER_BUTTON);
}

void Application::ProcessSessionTimers() {
    const uint32_t now_ms = static_cast<uint32_t>(esp_timer_get_time() / 1000ULL);

    // 推流中 → 兜底超时（防止云端 VAD 不工作）
    if (streaming_session_active_ && state_ == DeviceState::kListening && listening_started_ms_ != 0) {
        const uint32_t elapsed_ms = now_ms - listening_started_ms_;
        if (elapsed_ms >= kListeningAutoStopMs) {
            ESP_LOGI(TAG, "listening auto-stop timeout elapsed=%u ms", static_cast<unsigned>(elapsed_ms));
            PauseStreaming("AUTO STOP");
            return;
        }
    }

    // 整个会话超时（多轮对话总时长兜底）
    if (session_alive_ && session_started_ms_ != 0) {
        const uint32_t session_elapsed = now_ms - session_started_ms_;
        if (session_elapsed >= kContinueListenTimeoutMs) {
            ESP_LOGI(TAG, "session timeout elapsed=%u ms, ending", static_cast<unsigned>(session_elapsed));
            EndSession("SESSION TIMEOUT", false, AbortReason::kNone);
        }
    }
}

void Application::StartListeningSession(const std::string &wake_text) {
    if (!protocol_ || streaming_session_active_) {
        return;
    }
    wake_pending_ = false;
    if (wake_service_ && wake_service_->IsReady()) {
        wake_service_->SetEnabled(false);
    }
    // 播放唤醒回复
    const uint8_t *wake_reply_wav = nullptr;
    size_t wake_reply_wav_size = 0;
    if (FindEmbeddedWavAsset("wake_reply", &wake_reply_wav, &wake_reply_wav_size) &&
        wake_reply_wav_size > 0) {
        esp_err_t play_err = speaker_output_.PlayWav(wake_reply_wav, wake_reply_wav_size);
        if (play_err != ESP_OK) {
            ESP_LOGW(TAG, "wake reply wav playback failed: %s", esp_err_to_name(play_err));
        } else {
            ESP_LOGI(TAG, "wake reply wav played asset=wake_reply bytes=%u",
                     static_cast<unsigned>(wake_reply_wav_size));
        }
    }
    // 开始推流
    protocol_->SendStartListening(ListeningMode::kAutoStop);
    if (audio_uplink_) {
        audio_uplink_->SetStreamingEnabled(true);
    }
    streaming_session_active_ = true;
    session_alive_ = true;
    const uint32_t now_ms = static_cast<uint32_t>(esp_timer_get_time() / 1000ULL);
    listening_started_ms_ = now_ms;
    session_started_ms_ = now_ms;
    UpdateState(DeviceState::kListening, "LISTENING");
    ESP_LOGI(TAG, "session started wake=%s mode=auto", wake_text.c_str());
}

void Application::ResumeListening() {
    if (!protocol_ || !session_alive_) {
        ESP_LOGI(TAG, "resume listening skipped: no active session");
        return;
    }
    // 重新开始推流（多轮对话第 N 轮）
    protocol_->SendStartListening(ListeningMode::kAutoStop);
    if (audio_uplink_) {
        audio_uplink_->SetStreamingEnabled(true);
    }
    streaming_session_active_ = true;
    listening_started_ms_ = static_cast<uint32_t>(esp_timer_get_time() / 1000ULL);
    UpdateState(DeviceState::kListening, "LISTENING (continue)");
    ESP_LOGI(TAG, "listening resumed for multi-turn");
}

void Application::PauseStreaming(const char *reason) {
    // 停止推流但保持会话活跃（等待 stt → tts 循环）
    if (audio_uplink_) {
        audio_uplink_->SetStreamingEnabled(false);
    }
    if (streaming_session_active_) {
        protocol_->SendStopListening();
    }
    streaming_session_active_ = false;
    listening_started_ms_ = 0;
    // session_alive_ 保持 true，等待 tts stop 后 ResumeListening
    ESP_LOGI(TAG, "streaming paused reason=%s session_alive=1", reason ? reason : "");
    UpdateState(DeviceState::kListening, reason ? reason : "PAUSED");
}

void Application::EndSession(const char *reason, bool send_abort, AbortReason abort_reason) {
    if (!protocol_) {
        return;
    }
    pending_stop_after_playback_ = false;
    if (audio_uplink_) {
        audio_uplink_->SetStreamingEnabled(false);
    }
    if (audio_downlink_) {
        audio_downlink_->StopAndDrain();
    }
    if (streaming_session_active_ || session_alive_) {
        if (send_abort) {
            protocol_->SendAbortSpeaking(abort_reason);
        } else {
            protocol_->SendStopListening();
        }
    }
    streaming_session_active_ = false;
    session_alive_ = false;
    wake_pending_ = false;
    listening_started_ms_ = 0;
    session_started_ms_ = 0;
    if (wake_service_ && wake_service_->IsReady()) {
        wake_service_->SetEnabled(true);
    }
    const char *detail = (reason && reason[0] != '\0') ? reason : "IDLE";
    UpdateState(DeviceState::kIdle, detail);
    ESP_LOGI(TAG, "session ended reason=%s", detail);
}

void Application::UpdateState(DeviceState state, const std::string &detail) {
    state_ = state;
    EnqueueStatus(state, detail);
}

}  // namespace edge_volly
