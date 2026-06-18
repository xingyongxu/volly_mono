#pragma once

#include <cstddef>
#include <cstdint>
#include <string>

namespace edge_volly {

struct EmbeddedWavAsset {
    const char *name;
    const uint8_t *data;
    size_t size;
};

bool FindEmbeddedWavAsset(const std::string &name, const uint8_t **data, size_t *size);
std::string ListEmbeddedWavAssetNames();

}  // namespace edge_volly

