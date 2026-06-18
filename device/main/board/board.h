// 板级总初始化（任务 1 + 任务 2 引脚冲突静态检查）
#pragma once

#include "esp_err.h"

#ifdef __cplusplus
extern "C" {
#endif

// 初始化 NVS、事件循环、网络栈等基础系统资源
esp_err_t board_system_init(void);

#ifdef __cplusplus
}
#endif
