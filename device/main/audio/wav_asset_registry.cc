#include "audio/wav_asset_registry.h"

namespace edge_volly {

extern const uint8_t wake_reply_wav_start[] asm("_binary_wake_reply_wav_start");
extern const uint8_t wake_reply_wav_end[] asm("_binary_wake_reply_wav_end");

namespace {

const EmbeddedWavAsset kAssets[] = {
    {"wake_reply", wake_reply_wav_start, static_cast<size_t>(wake_reply_wav_end - wake_reply_wav_start)},
};

}  // namespace

bool FindEmbeddedWavAsset(const std::string &name, const uint8_t **data, size_t *size) {
    if (data == nullptr || size == nullptr) {
        return false;
    }
    for (const auto &asset : kAssets) {
        if (name == asset.name) {
            *data = asset.data;
            *size = asset.size;
            return true;
        }
    }
    return false;
}

std::string ListEmbeddedWavAssetNames() {
    std::string out;
    for (size_t i = 0; i < (sizeof(kAssets) / sizeof(kAssets[0])); ++i) {
        if (!out.empty()) {
            out += ", ";
        }
        out += kAssets[i].name;
    }
    return out;
}

}  // namespace edge_volly

