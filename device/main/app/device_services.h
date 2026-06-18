#pragma once

#include <stddef.h>
#include <stdint.h>

#include <string>
#include <vector>

#include "esp_err.h"
#include "servo/servo_choreographer.h"

namespace edge_volly {

class IStatusDisplay {
public:
    virtual ~IStatusDisplay() = default;
    virtual esp_err_t ShowStatus(const std::string &text) = 0;
};

class ISpeaker {
public:
    virtual ~ISpeaker() = default;
    virtual esp_err_t PlayBeep() = 0;
    virtual esp_err_t PlayWav(const void *data, size_t size) = 0;
};

class IServoController {
public:
    virtual ~IServoController() = default;
    virtual esp_err_t SetAngle(int servo_index, float angle_deg) = 0;
    virtual esp_err_t CenterAll() = 0;
    virtual esp_err_t RegisterMotion(const MotionSequence &motion) = 0;
    virtual esp_err_t PlayMotion(const std::string &name) = 0;
    virtual void StopMotion() = 0;
    virtual std::vector<std::string> ListMotions() const = 0;
};

class IMicrophone {
public:
    virtual ~IMicrophone() = default;
    virtual esp_err_t Read(void *buf, size_t max_bytes, size_t *out_bytes,
                           uint32_t timeout_ms) = 0;
};

class LegacyStatusDisplay final : public IStatusDisplay {
public:
    esp_err_t ShowStatus(const std::string &text) override;
};

class LegacySpeaker final : public ISpeaker {
public:
    esp_err_t PlayBeep() override;
    esp_err_t PlayWav(const void *data, size_t size) override;
};

class LegacyServoController final : public IServoController {
public:
    esp_err_t SetAngle(int servo_index, float angle_deg) override;
    esp_err_t CenterAll() override;
    esp_err_t RegisterMotion(const MotionSequence &motion) override;
    esp_err_t PlayMotion(const std::string &name) override;
    void StopMotion() override;
    std::vector<std::string> ListMotions() const override;

private:
    ServoChoreographer choreographer_;
};

class LegacyMicrophone final : public IMicrophone {
public:
    esp_err_t Read(void *buf, size_t max_bytes, size_t *out_bytes,
                   uint32_t timeout_ms) override;
};

}  // namespace edge_volly
