#include "wifi/credentials_store.h"

#include <algorithm>
#include <array>
#include <cstring>
#include <vector>

#include "cJSON.h"
#include "esp_mac.h"
#include "esp_random.h"
#include "nvs.h"
#include "mbedtls/aes.h"
#include "mbedtls/sha256.h"

namespace edge_volly::wifi {

namespace {

constexpr char kNamespace[] = "wifi_portal";
constexpr char kBlobKey[] = "credentials";
constexpr char kBlobMagic[] = "EVW1";
constexpr char kKeySalt[] = "edge_volly.wifi.portal.v1";

}  // namespace

esp_err_t CredentialsStore::Load(std::vector<StoredCredential> *credentials) const {
    if (credentials == nullptr) {
        return ESP_ERR_INVALID_ARG;
    }
    credentials->clear();

    nvs_handle_t handle = 0;
    esp_err_t err = nvs_open(kNamespace, NVS_READONLY, &handle);
    if (err == ESP_ERR_NVS_NOT_FOUND) {
        return ESP_OK;
    }
    if (err != ESP_OK) {
        return err;
    }

    size_t blob_size = 0;
    err = nvs_get_blob(handle, kBlobKey, nullptr, &blob_size);
    if (err == ESP_ERR_NVS_NOT_FOUND) {
        nvs_close(handle);
        return ESP_OK;
    }
    if (err != ESP_OK) {
        nvs_close(handle);
        return err;
    }

    std::vector<uint8_t> blob(blob_size);
    err = nvs_get_blob(handle, kBlobKey, blob.data(), &blob_size);
    nvs_close(handle);
    if (err != ESP_OK) {
        return err;
    }

    std::string plaintext;
    err = Decrypt(blob.data(), blob.size(), &plaintext);
    if (err != ESP_OK) {
        return err;
    }

    cJSON *root = cJSON_Parse(plaintext.c_str());
    if (root == nullptr) {
        return ESP_ERR_INVALID_STATE;
    }

    cJSON *entries = cJSON_GetObjectItem(root, "entries");
    if (cJSON_IsArray(entries)) {
        cJSON *entry = nullptr;
        cJSON_ArrayForEach(entry, entries) {
            cJSON *ssid = cJSON_GetObjectItem(entry, "ssid");
            cJSON *password = cJSON_GetObjectItem(entry, "password");
            if (cJSON_IsString(ssid) && cJSON_IsString(password) &&
                std::strlen(ssid->valuestring) > 0) {
                StoredCredential credential;
                credential.ssid = ssid->valuestring;
                credential.password = password->valuestring;
                credentials->push_back(std::move(credential));
            }
        }
    }

    cJSON_Delete(root);
    return ESP_OK;
}

esp_err_t CredentialsStore::Save(const std::vector<StoredCredential> &credentials) const {
    nvs_handle_t handle = 0;
    esp_err_t err = nvs_open(kNamespace, NVS_READWRITE, &handle);
    if (err != ESP_OK) {
        return err;
    }

    if (credentials.empty()) {
        err = nvs_erase_key(handle, kBlobKey);
        if (err == ESP_ERR_NVS_NOT_FOUND) {
            err = ESP_OK;
        }
        if (err == ESP_OK) {
            err = nvs_commit(handle);
        }
        nvs_close(handle);
        return err;
    }

    cJSON *root = cJSON_CreateObject();
    cJSON *entries = cJSON_CreateArray();
    cJSON_AddNumberToObject(root, "version", 1);
    cJSON_AddItemToObject(root, "entries", entries);

    for (const auto &credential : credentials) {
        cJSON *entry = cJSON_CreateObject();
        cJSON_AddStringToObject(entry, "ssid", credential.ssid.c_str());
        cJSON_AddStringToObject(entry, "password", credential.password.c_str());
        cJSON_AddItemToArray(entries, entry);
    }

    char *json = cJSON_PrintUnformatted(root);
    cJSON_Delete(root);
    if (json == nullptr) {
        nvs_close(handle);
        return ESP_ERR_NO_MEM;
    }

    std::vector<uint8_t> blob;
    err = Encrypt(json, &blob);
    cJSON_free(json);
    if (err != ESP_OK) {
        nvs_close(handle);
        return err;
    }

    err = nvs_set_blob(handle, kBlobKey, blob.data(), blob.size());
    if (err == ESP_OK) {
        err = nvs_commit(handle);
    }
    nvs_close(handle);
    return err;
}

esp_err_t CredentialsStore::AddOrUpdate(const StoredCredential &credential,
                                        size_t max_credentials) const {
    std::vector<StoredCredential> credentials;
    esp_err_t err = Load(&credentials);
    if (err != ESP_OK) {
        return err;
    }

    credentials.erase(
        std::remove_if(credentials.begin(), credentials.end(),
                       [&credential](const StoredCredential &item) {
                           return item.ssid == credential.ssid;
                       }),
        credentials.end());
    credentials.insert(credentials.begin(), credential);
    if (credentials.size() > max_credentials) {
        credentials.resize(max_credentials);
    }
    return Save(credentials);
}

esp_err_t CredentialsStore::Remove(const std::string &ssid) const {
    std::vector<StoredCredential> credentials;
    esp_err_t err = Load(&credentials);
    if (err != ESP_OK) {
        return err;
    }

    credentials.erase(
        std::remove_if(credentials.begin(), credentials.end(),
                       [&ssid](const StoredCredential &item) {
                           return item.ssid == ssid;
                       }),
        credentials.end());
    return Save(credentials);
}

esp_err_t CredentialsStore::Clear() const {
    return Save({});
}

esp_err_t CredentialsStore::Encrypt(const std::string &plaintext,
                                    std::vector<uint8_t> *blob) const {
    if (blob == nullptr) {
        return ESP_ERR_INVALID_ARG;
    }

    uint8_t key[32] = {0};
    DeriveKey(key);

    std::array<uint8_t, 16> nonce = {};
    esp_fill_random(nonce.data(), nonce.size());

    std::vector<uint8_t> ciphertext(plaintext.size());
    std::array<uint8_t, 16> stream_block = {};
    std::array<uint8_t, 16> nonce_counter = nonce;
    size_t nc_off = 0;

    mbedtls_aes_context aes;
    mbedtls_aes_init(&aes);
    int ret = mbedtls_aes_setkey_enc(&aes, key, sizeof(key) * 8);
    if (ret == 0 && !plaintext.empty()) {
        ret = mbedtls_aes_crypt_ctr(&aes,
                                    plaintext.size(),
                                    &nc_off,
                                    nonce_counter.data(),
                                    stream_block.data(),
                                    reinterpret_cast<const unsigned char *>(plaintext.data()),
                                    ciphertext.data());
    }
    mbedtls_aes_free(&aes);
    std::memset(key, 0, sizeof(key));

    if (ret != 0) {
        return ESP_FAIL;
    }

    blob->assign(kBlobMagic, kBlobMagic + 4);
    blob->insert(blob->end(), nonce.begin(), nonce.end());
    blob->insert(blob->end(), ciphertext.begin(), ciphertext.end());
    return ESP_OK;
}

esp_err_t CredentialsStore::Decrypt(const void *blob_data, size_t blob_size,
                                    std::string *plaintext) const {
    if (blob_data == nullptr || plaintext == nullptr || blob_size < 20) {
        return ESP_ERR_INVALID_ARG;
    }

    const uint8_t *data = static_cast<const uint8_t *>(blob_data);
    if (std::memcmp(data, kBlobMagic, 4) != 0) {
        return ESP_ERR_INVALID_STATE;
    }

    uint8_t key[32] = {0};
    DeriveKey(key);

    std::array<uint8_t, 16> nonce_counter = {};
    std::memcpy(nonce_counter.data(), data + 4, nonce_counter.size());
    std::array<uint8_t, 16> stream_block = {};
    size_t nc_off = 0;

    const size_t ciphertext_size = blob_size - 20;
    std::vector<uint8_t> decrypted(ciphertext_size);

    mbedtls_aes_context aes;
    mbedtls_aes_init(&aes);
    int ret = mbedtls_aes_setkey_enc(&aes, key, sizeof(key) * 8);
    if (ret == 0 && ciphertext_size > 0) {
        ret = mbedtls_aes_crypt_ctr(&aes,
                                    ciphertext_size,
                                    &nc_off,
                                    nonce_counter.data(),
                                    stream_block.data(),
                                    data + 20,
                                    decrypted.data());
    }
    mbedtls_aes_free(&aes);
    std::memset(key, 0, sizeof(key));

    if (ret != 0) {
        return ESP_FAIL;
    }

    plaintext->assign(reinterpret_cast<const char *>(decrypted.data()), decrypted.size());
    return ESP_OK;
}

void CredentialsStore::DeriveKey(uint8_t key[32]) const {
    uint8_t mac[6] = {0};
    esp_read_mac(mac, ESP_MAC_WIFI_STA);
    mbedtls_sha256_context sha;
    mbedtls_sha256_init(&sha);
    mbedtls_sha256_starts(&sha, 0);
    mbedtls_sha256_update(&sha,
                          reinterpret_cast<const unsigned char *>(kKeySalt),
                          std::strlen(kKeySalt));
    mbedtls_sha256_update(&sha, mac, sizeof(mac));
    mbedtls_sha256_finish(&sha, key);
    mbedtls_sha256_free(&sha);
}

}  // namespace edge_volly::wifi
