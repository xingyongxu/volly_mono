#pragma once

#include <cstddef>
#include <cstdint>
#include <string>
#include <vector>

#include "esp_err.h"

namespace edge_volly::wifi {

struct StoredCredential {
    std::string ssid;
    std::string password;
};

class CredentialsStore {
public:
    esp_err_t Load(std::vector<StoredCredential> *credentials) const;
    esp_err_t Save(const std::vector<StoredCredential> &credentials) const;
    esp_err_t AddOrUpdate(const StoredCredential &credential, size_t max_credentials) const;
    esp_err_t Remove(const std::string &ssid) const;
    esp_err_t Clear() const;

private:
    esp_err_t Encrypt(const std::string &plaintext, std::vector<uint8_t> *blob) const;
    esp_err_t Decrypt(const void *blob_data, size_t blob_size, std::string *plaintext) const;
    void DeriveKey(uint8_t key[32]) const;
};

}  // namespace edge_volly::wifi
