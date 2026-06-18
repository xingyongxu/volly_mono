#include "app/device_services.h"

#include "audio/mic.h"
#include "audio/speaker.h"
#include "display/display.h"
#include "esp_check.h"
#include "servo/servo.h"

namespace edge_volly {

esp_err_t LegacyStatusDisplay::ShowStatus(const std::string &text) {
    return display_show_status(text.c_str());
}

esp_err_t LegacySpeaker::PlayBeep() {
    return speaker_play_beep();
}

esp_err_t LegacySpeaker::PlayWav(const void *data, size_t size) {
    return speaker_play_wav(data, size);
}

esp_err_t LegacyServoController::SetAngle(int servo_index, float angle_deg) {
    if (servo_index < 0 || servo_index >= SERVO_COUNT) {
        return ESP_ERR_INVALID_ARG;
    }
    return servo_set_angle(static_cast<servo_id_t>(servo_index), angle_deg);
}

esp_err_t LegacyServoController::CenterAll() {
    ESP_RETURN_ON_ERROR(SetAngle(SERVO_ID_1, 90.0f), "servo", "failed to center servo 1");
    ESP_RETURN_ON_ERROR(SetAngle(SERVO_ID_2, 90.0f), "servo", "failed to center servo 2");
    return ESP_OK;
}

esp_err_t LegacyServoController::RegisterMotion(const MotionSequence &motion) {
    return choreographer_.RegisterMotion(motion);
}

esp_err_t LegacyServoController::PlayMotion(const std::string &name) {
    return choreographer_.PlayMotion(name);
}

void LegacyServoController::StopMotion() {
    choreographer_.StopCurrent();
}

std::vector<std::string> LegacyServoController::ListMotions() const {
    return choreographer_.ListMotions();
}

esp_err_t LegacyMicrophone::Read(void *buf, size_t max_bytes, size_t *out_bytes,
                                 uint32_t timeout_ms) {
    return mic_read(buf, max_bytes, out_bytes, timeout_ms);
}

}  // namespace edge_volly
