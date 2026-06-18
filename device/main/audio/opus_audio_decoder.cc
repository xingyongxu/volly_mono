#include "audio/opus_audio_decoder.h"

#include "decoder/impl/esp_opus_dec.h"
#include "esp_audio_types.h"
#include "esp_log.h"
#include "simple_dec/esp_audio_simple_dec.h"

namespace edge_volly {

static const char *TAG = "opus_decoder";

OpusAudioDecoder::~OpusAudioDecoder() {
    Deinit();
}

esp_err_t OpusAudioDecoder::Init() {
    if (handle_ != nullptr) {
        return ESP_OK;
    }

    esp_opus_dec_cfg_t opus_cfg = {};
    opus_cfg.sample_rate = ESP_AUDIO_SAMPLE_RATE_16K;
    opus_cfg.channel = ESP_AUDIO_MONO;
    opus_cfg.frame_duration = ESP_OPUS_DEC_FRAME_DURATION_60_MS;
    opus_cfg.self_delimited = false;

    // Register OPUS decoder with the simple_dec framework.
    esp_audio_err_t reg_err = esp_opus_dec_register();
    if (reg_err != ESP_AUDIO_ERR_OK) {
        ESP_LOGW(TAG, "opus_dec_register: %d (may already be registered)",
                 static_cast<int>(reg_err));
    }

    esp_audio_simple_dec_cfg_t cfg = {};
    cfg.dec_type = ESP_AUDIO_SIMPLE_DEC_TYPE_RAW_OPUS;
    cfg.dec_cfg = &opus_cfg;
    cfg.cfg_size = sizeof(opus_cfg);
    cfg.use_frame_dec = true;

    esp_audio_simple_dec_handle_t handle = nullptr;
    esp_audio_err_t err = esp_audio_simple_dec_open(&cfg, &handle);
    if (err != ESP_AUDIO_ERR_OK || handle == nullptr) {
        ESP_LOGE(TAG, "simple_dec_open failed: %d", static_cast<int>(err));
        return ESP_FAIL;
    }

    handle_ = handle;
    ESP_LOGI(TAG, "opus simple decoder ready (raw frames) pcm_buf=%u",
             static_cast<unsigned>(kPcmBufferBytes));
    return ESP_OK;
}

void OpusAudioDecoder::Deinit() {
    if (handle_ != nullptr) {
        esp_audio_simple_dec_close(
            static_cast<esp_audio_simple_dec_handle_t>(handle_));
        handle_ = nullptr;
    }
}

bool OpusAudioDecoder::IsReady() const {
    return handle_ != nullptr;
}

esp_err_t OpusAudioDecoder::Decode(const uint8_t *opus_data, size_t opus_len,
                                    std::vector<uint8_t> *pcm_out) {
    if (!IsReady() || opus_data == nullptr || opus_len == 0 || pcm_out == nullptr) {
        return ESP_ERR_INVALID_ARG;
    }

    pcm_out->resize(kPcmBufferBytes);

    esp_audio_simple_dec_raw_t raw = {};
    raw.buffer = const_cast<uint8_t *>(opus_data);
    raw.len = static_cast<uint32_t>(opus_len);
    raw.eos = false;
    raw.consumed = 0;

    esp_audio_simple_dec_out_t frame = {};
    frame.buffer = pcm_out->data();
    frame.len = static_cast<uint32_t>(pcm_out->size());
    frame.decoded_size = 0;

    auto handle = static_cast<esp_audio_simple_dec_handle_t>(handle_);
    esp_audio_err_t err = esp_audio_simple_dec_process(handle, &raw, &frame);
    if (err != ESP_AUDIO_ERR_OK) {
        ESP_LOGW(TAG, "decode failed: %d in=%u consumed=%u",
                 static_cast<int>(err),
                 static_cast<unsigned>(opus_len),
                 static_cast<unsigned>(raw.consumed));
        pcm_out->clear();
        return ESP_FAIL;
    }

    pcm_out->resize(frame.decoded_size);
    return ESP_OK;
}

void OpusAudioDecoder::Reset() {
    if (handle_ != nullptr) {
        esp_audio_simple_dec_reset(
            static_cast<esp_audio_simple_dec_handle_t>(handle_));
    }
}

}  // namespace edge_volly
