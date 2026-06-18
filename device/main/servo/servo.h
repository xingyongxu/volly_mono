// 舵机控制（任务 7）
// 使用 LEDC 50Hz PWM，标准 0.5ms ~ 2.5ms 脉宽对应 0° ~ 180°。
#pragma once

#include <stdint.h>
#include "esp_err.h"

#ifdef __cplusplus
extern "C" {
#endif

typedef enum {
    SERVO_ID_1 = 0,
    SERVO_ID_2 = 1,
    SERVO_COUNT,
} servo_id_t;

esp_err_t servo_init(void);

// 设置角度（0~180）
esp_err_t servo_set_angle(servo_id_t id, float angle_deg);

#ifdef __cplusplus
}
#endif
