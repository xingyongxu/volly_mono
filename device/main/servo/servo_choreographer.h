// 舵机动作编排器
// 支持注册命名关键帧序列，触发时本地按时间轴执行。
#pragma once

#include <stdint.h>
#include <string>
#include <vector>

#include "esp_err.h"

namespace edge_volly {

// 单个关键帧中一个舵机的目标
struct ServoTarget {
    int servo_id;       // 0-based
    float angle_deg;    // 0~180
};

// 关键帧：延迟 + 多个舵机同时到位
struct Keyframe {
    uint32_t delay_ms;  // 距上一帧的等待时间（第一帧为距动作开始的延迟）
    std::vector<ServoTarget> targets;
};

// 一个命名动作编排
struct MotionSequence {
    std::string name;
    std::vector<Keyframe> keyframes;
};

class ServoChoreographer {
public:
    static constexpr int kMaxMotions = 20;
    static constexpr int kMaxKeyframesPerMotion = 50;

    ServoChoreographer() = default;

    // 注册/覆盖一个命名动作（同名覆盖）
    esp_err_t RegisterMotion(const MotionSequence &motion);

    // 触发执行一个命名动作（异步，创建 FreeRTOS 任务执行）
    esp_err_t PlayMotion(const std::string &name);

    // 停止当前正在播放的动作
    void StopCurrent();

    // 查询已注册动作列表
    std::vector<std::string> ListMotions() const;

    // 是否正在执行动作
    bool IsPlaying() const { return playing_; }

private:
    static void PlaybackTask(void *arg);

    std::vector<MotionSequence> motions_;
    volatile bool playing_ = false;
    volatile bool stop_requested_ = false;
    const MotionSequence *current_motion_ = nullptr;
};

}  // namespace edge_volly
