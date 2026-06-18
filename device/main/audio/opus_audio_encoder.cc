#include "audio/opus_audio_encoder.h"

#include "encoder/impl/esp_opus_enc.h"
#include "esp_audio_types.h"
#include "esp_log.h"

namespace edge_volly {

static const char *TAG = "opus_encoder";
static constexpr int kOpusSampleRate = 16000;
static constexpr int kOpusFrameDurationMs = 60;

OpusAudioEncoder::~OpusAudioEncoder() {
    Deinit();
}

esp_err_t OpusAudioEncoder::Init() {
    if (handle_ != nullptr) {
        return ESP_OK;
    }

    esp_opus_enc_config_t config = ESP_OPUS_ENC_CONFIG_DEFAULT();
    config.sample_rate = ESP_AUDIO_SAMPLE_RATE_16K;
    config.channel = ESP_AUDIO_MONO;
    config.bits_per_sample = ESP_AUDIO_BIT16;
    config.bitrate = ESP_OPUS_BITRATE_AUTO;
    config.frame_duration = ESP_OPUS_ENC_FRAME_DURATION_60_MS;
    config.application_mode = ESP_OPUS_ENC_APPLICATION_AUDIO;
    config.complexity = 0;
    config.enable_fec = false;
    config.enable_dtx = true;
    config.enable_vbr = true;

    void *handle = nullptr;
    esp_audio_err_t err = esp_opus_enc_open(&config, sizeof(config), &handle);
    if (err != ESP_AUDIO_ERR_OK || handle == nullptr) {
        ESP_LOGE(TAG, "esp_opus_enc_open failed: %d", static_cast<int>(err));
        return ESP_FAIL;
    }

    int in_size = 0;
    int out_size = 0;
    err = esp_opus_enc_get_frame_size(handle, &in_size, &out_size);
    if (err != ESP_AUDIO_ERR_OK || in_size <= 0 || out_size <= 0) {
        ESP_LOGE(TAG, "esp_opus_enc_get_frame_size failed: %d", static_cast<int>(err));
        esp_opus_enc_close(handle);
        return ESP_FAIL;
    }

    handle_ = handle;
    input_frame_bytes_ = in_size;
    output_frame_bytes_ = out_size;
    ESP_LOGI(TAG, "opus encoder ready in=%d out=%d", input_frame_bytes_, output_frame_bytes_);
    return ESP_OK;
}

void OpusAudioEncoder::Deinit() {
    if (handle_ != nullptr) {
        esp_opus_enc_close(handle_);
        handle_ = nullptr;
    }
    input_frame_bytes_ = 0;
    output_frame_bytes_ = 0;
}

size_t OpusAudioEncoder::PcmFrameBytes() const {
    return static_cast<size_t>(input_frame_bytes_ > 0 ? input_frame_bytes_ : 0);
}

int OpusAudioEncoder::FrameDurationMs() const {
    return kOpusFrameDurationMs;
}

int OpusAudioEncoder::SampleRate() const {
    return kOpusSampleRate;
}

bool OpusAudioEncoder::IsReady() const {
    return handle_ != nullptr && input_frame_bytes_ > 0 && output_frame_bytes_ > 0;
}

esp_err_t OpusAudioEncoder::Encode(const int16_t *pcm, size_t pcm_bytes, std::vector<uint8_t> *opus_out) {
    if (!IsReady() || pcm == nullptr || opus_out == nullptr ||
        pcm_bytes != static_cast<size_t>(input_frame_bytes_)) {
        return ESP_ERR_INVALID_ARG;
    }

    opus_out->assign(static_cast<size_t>(output_frame_bytes_), 0);

    esp_audio_enc_in_frame_t in_frame = {
        .buffer = reinterpret_cast<uint8_t *>(const_cast<int16_t *>(pcm)),
        .len = static_cast<uint32_t>(pcm_bytes),
    };
    esp_audio_enc_out_frame_t out_frame = {
        .buffer = opus_out->data(),
        .len = static_cast<uint32_t>(opus_out->size()),
        .encoded_bytes = 0,
        .pts = 0,
    };

    esp_audio_err_t err = esp_opus_enc_process(handle_, &in_frame, &out_frame);
    if (err != ESP_AUDIO_ERR_OK) {
        ESP_LOGW(TAG, "esp_opus_enc_process failed: %d", static_cast<int>(err));
        opus_out->clear();
        return ESP_FAIL;
    }

    opus_out->resize(out_frame.encoded_bytes);
    return ESP_OK;
}

}  // namespace edge_volly
