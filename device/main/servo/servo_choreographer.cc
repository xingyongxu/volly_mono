#include "servo/servo_choreographer.h"
#include "servo/servo.h"

#include <algorithm>

#include "esp_log.h"
#include "freertos/FreeRTOS.h"
#include "freertos/task.h"

namespace edge_volly {

static const char *TAG = "choreographer";

esp_err_t ServoChoreographer::RegisterMotion(const MotionSequence &motion) {
    if (motion.name.empty()) {
        ESP_LOGE(TAG, "motion name cannot be empty");
        return ESP_ERR_INVALID_ARG;
    }
    if (motion.keyframes.empty()) {
        ESP_LOGE(TAG, "motion '%s' has no keyframes", motion.name.c_str());
        return ESP_ERR_INVALID_ARG;
    }
    if (motion.keyframes.size() > kMaxKeyframesPerMotion) {
        ESP_LOGE(TAG, "motion '%s' has %u keyframes (max %d)",
                 motion.name.c_str(), (unsigned)motion.keyframes.size(), kMaxKeyframesPerMotion);
        return ESP_ERR_INVALID_ARG;
    }

    // 同名覆盖
    auto it = std::find_if(motions_.begin(), motions_.end(),
                           [&](const MotionSequence &m) { return m.name == motion.name; });
    if (it != motions_.end()) {
        *it = motion;
        ESP_LOGI(TAG, "motion '%s' updated (%u keyframes)",
                 motion.name.c_str(), (unsigned)motion.keyframes.size());
        return ESP_OK;
    }

    if ((int)motions_.size() >= kMaxMotions) {
        ESP_LOGE(TAG, "motion registry full (%d/%d)", (int)motions_.size(), kMaxMotions);
        return ESP_ERR_NO_MEM;
    }

    motions_.push_back(motion);
    ESP_LOGI(TAG, "motion '%s' registered (%u keyframes)",
             motion.name.c_str(), (unsigned)motion.keyframes.size());
    return ESP_OK;
}

esp_err_t ServoChoreographer::PlayMotion(const std::string &name) {
    if (playing_) {
        ESP_LOGW(TAG, "already playing, stopping current");
        StopCurrent();
        // 等待任务退出
        for (int i = 0; i < 50 && playing_; ++i) {
            vTaskDelay(pdMS_TO_TICKS(10));
        }
    }

    auto it = std::find_if(motions_.begin(), motions_.end(),
                           [&](const MotionSequence &m) { return m.name == name; });
    if (it == motions_.end()) {
        ESP_LOGE(TAG, "motion '%s' not found", name.c_str());
        return ESP_ERR_NOT_FOUND;
    }

    current_motion_ = &(*it);
    stop_requested_ = false;
    playing_ = true;

    BaseType_t ret = xTaskCreate(PlaybackTask, "servo_play", 2048, this, tskIDLE_PRIORITY + 3, nullptr);
    if (ret != pdPASS) {
        playing_ = false;
        current_motion_ = nullptr;
        ESP_LOGE(TAG, "failed to create playback task");
        return ESP_FAIL;
    }

    ESP_LOGI(TAG, "playing motion '%s'", name.c_str());
    return ESP_OK;
}

void ServoChoreographer::StopCurrent() {
    stop_requested_ = true;
}

std::vector<std::string> ServoChoreographer::ListMotions() const {
    std::vector<std::string> names;
    names.reserve(motions_.size());
    for (const auto &m : motions_) {
        names.push_back(m.name);
    }
    return names;
}

void ServoChoreographer::PlaybackTask(void *arg) {
    auto *self = static_cast<ServoChoreographer *>(arg);
    const MotionSequence *motion = self->current_motion_;

    ESP_LOGI(TAG, "playback start: '%s' (%u keyframes)",
             motion->name.c_str(), (unsigned)motion->keyframes.size());

    for (const auto &kf : motion->keyframes) {
        if (self->stop_requested_) break;

        if (kf.delay_ms > 0) {
            vTaskDelay(pdMS_TO_TICKS(kf.delay_ms));
        }
        if (self->stop_requested_) break;

        for (const auto &target : kf.targets) {
            servo_set_angle(static_cast<servo_id_t>(target.servo_id), target.angle_deg);
        }
    }

    ESP_LOGI(TAG, "playback done: '%s'%s", motion->name.c_str(),
             self->stop_requested_ ? " (stopped)" : "");
    self->current_motion_ = nullptr;
    self->playing_ = false;
    vTaskDelete(nullptr);
}

}  // namespace edge_volly
