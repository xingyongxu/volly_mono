#include "servo.h"
#include "pinout.h"

#include "esp_log.h"
#include "driver/ledc.h"

static const char *TAG = "servo";

#define SERVO_TIMER         LEDC_TIMER_0
#define SERVO_MODE          LEDC_LOW_SPEED_MODE
#define SERVO_FREQ_HZ       50
#define SERVO_DUTY_RES      LEDC_TIMER_14_BIT      // 14-bit -> 16384
#define SERVO_DUTY_MAX      ((1 << 14) - 1)

#define SERVO_MIN_PULSE_US  500     // 0°
#define SERVO_MAX_PULSE_US  2500    // 180°
#define SERVO_PERIOD_US     (1000000 / SERVO_FREQ_HZ)  // 20000us

static const struct {
    int gpio;
    ledc_channel_t channel;
} kServoMap[SERVO_COUNT] = {
    { PIN_SERVO_1, LEDC_CHANNEL_0 },
    { PIN_SERVO_2, LEDC_CHANNEL_1 },
};

static bool s_initialized = false;

esp_err_t servo_init(void) {
    if (s_initialized) return ESP_OK;

    ledc_timer_config_t timer_cfg = {};
    timer_cfg.speed_mode      = SERVO_MODE;
    timer_cfg.timer_num       = SERVO_TIMER;
    timer_cfg.duty_resolution = SERVO_DUTY_RES;
    timer_cfg.freq_hz         = SERVO_FREQ_HZ;
    timer_cfg.clk_cfg         = LEDC_AUTO_CLK;
    ESP_ERROR_CHECK(ledc_timer_config(&timer_cfg));

    for (int i = 0; i < SERVO_COUNT; ++i) {
        ledc_channel_config_t ch_cfg = {};
        ch_cfg.gpio_num   = kServoMap[i].gpio;
        ch_cfg.speed_mode = SERVO_MODE;
        ch_cfg.channel    = kServoMap[i].channel;
        ch_cfg.timer_sel  = SERVO_TIMER;
        ch_cfg.duty       = 0;
        ch_cfg.hpoint     = 0;
        ch_cfg.intr_type  = LEDC_INTR_DISABLE;
        ESP_ERROR_CHECK(ledc_channel_config(&ch_cfg));
    }

    s_initialized = true;
    ESP_LOGI(TAG, "servo initialized: %d channels @ %dHz",
             SERVO_COUNT, SERVO_FREQ_HZ);
    return ESP_OK;
}

esp_err_t servo_set_angle(servo_id_t id, float angle_deg) {
    if (!s_initialized) return ESP_ERR_INVALID_STATE;
    if (id >= SERVO_COUNT) return ESP_ERR_INVALID_ARG;
    if (angle_deg < 0.0f) angle_deg = 0.0f;
    if (angle_deg > 180.0f) angle_deg = 180.0f;

    // 角度 -> 脉宽 us
    float pulse_us = SERVO_MIN_PULSE_US +
                     (SERVO_MAX_PULSE_US - SERVO_MIN_PULSE_US) *
                     (angle_deg / 180.0f);
    uint32_t duty = (uint32_t)((pulse_us / SERVO_PERIOD_US) * SERVO_DUTY_MAX);

    ESP_LOGI(TAG, "servo %d set %.1f° -> pulse=%uus duty=%lu",
             id, angle_deg, (unsigned)pulse_us, duty);

    ESP_ERROR_CHECK(ledc_set_duty(SERVO_MODE, kServoMap[id].channel, duty));
    ESP_ERROR_CHECK(ledc_update_duty(SERVO_MODE, kServoMap[id].channel));
    return ESP_OK;
}
