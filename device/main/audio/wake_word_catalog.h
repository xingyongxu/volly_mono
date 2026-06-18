// Wake word candidate catalog (firmware built-in).
//
// Notes:
// - This catalog is for UI/selection and NVS persistence (pick by id).
// - Whether a phrase can be recognized depends on the actual ESP-SR MultiNet model.
//   Keep the list small and validate phrases empirically on-device.
#pragma once

#include <cstddef>
#include <cstdint>

namespace edge_volly {

enum class WakeLang : uint8_t {
    kZh = 0,
    kEn = 1,
};

struct WakeWordCandidate {
    uint16_t id;
    // The phrase to be recognized by MultiNet.
    const char *phrase;
    // Optional display label (can be same as phrase).
    const char *display;
};

// Chinese candidates:
// - phrase: the actual MultiNet command string, use pinyin separated by spaces
// - display: the human-readable wake word shown/logged/sent to server
static constexpr WakeWordCandidate kWakeCandidatesZh[] = {
    {1, "ni hao xiao zhi", "你好小智"},
    {2, "ni hao", "你好"},
    {3, "xiao du", "小度"},
    {4, "xiao ai", "小爱"},
    {5, "ni hao lao deng", "你好老登"},
    {6, "kai men", "开门"},
    {7, "kai shi", "开始"},
    {8, "ting yi xia", "停一下"},
};

// English candidates: keep to short phrases (<= 4 words recommended).
static constexpr WakeWordCandidate kWakeCandidatesEn[] = {
    {101, "hello", "hello"},
    {102, "hey", "hey"},
    {103, "hey volly", "hey volly"},
    {104, "ok volly", "ok volly"},
    {105, "hello boomer", "hello boomer"},
    {106, "wake up", "wake up"},
    {107, "listen", "listen"},
    {108, "start", "start"},
};

inline const WakeWordCandidate *WakeCandidates(WakeLang lang, size_t *out_count) {
    if (out_count) {
        *out_count = (lang == WakeLang::kEn)
                         ? (sizeof(kWakeCandidatesEn) / sizeof(kWakeCandidatesEn[0]))
                         : (sizeof(kWakeCandidatesZh) / sizeof(kWakeCandidatesZh[0]));
    }
    return (lang == WakeLang::kEn) ? kWakeCandidatesEn : kWakeCandidatesZh;
}

inline const WakeWordCandidate *FindWakeCandidateById(WakeLang lang, uint16_t id) {
    size_t n = 0;
    const WakeWordCandidate *list = WakeCandidates(lang, &n);
    for (size_t i = 0; i < n; ++i) {
        if (list[i].id == id) {
            return &list[i];
        }
    }
    return nullptr;
}

inline uint16_t DefaultWakeCandidateId(WakeLang lang) {
    return (lang == WakeLang::kEn) ? kWakeCandidatesEn[0].id : kWakeCandidatesZh[0].id;
}

// Preferred default used when NVS has no wake configuration yet.
// Keep fallback default (DefaultWakeCandidateId) stable as a conservative option.
inline uint16_t PreferredWakeCandidateId(WakeLang lang) {
    if (lang == WakeLang::kZh) {
        constexpr uint16_t kPreferredZhId = 5;  // ni hao lao deng
        if (FindWakeCandidateById(lang, kPreferredZhId) != nullptr) {
            return kPreferredZhId;
        }
    }
    return DefaultWakeCandidateId(lang);
}

}  // namespace edge_volly
