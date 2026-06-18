set(SOURCES
    "app/application.cc"
    "app/device_services.cc"
    "main.cc"
    "board/board.cc"
    "control/mcp_server.cc"
    "display/display.cc"
    "audio/mic.cc"
    "audio/opus_audio_encoder.cc"
    "audio/opus_audio_decoder.cc"
    "audio/audio_uplink_pipeline.cc"
    "audio/audio_downlink_pipeline.cc"
    "audio/wake_config.cc"
    "audio/wake_service.cc"
    "audio/wav_asset_registry.cc"
    "audio/wake_model_loader_example.cc"
    "audio/speaker.cc"
    "audio/speaker_output.cc"
    "network/network_manager.cc"
    "protocol/protocol.cc"
    "protocol/null_protocol.cc"
    "protocol/websocket_protocol.cc"
    "wifi/credentials_store.cc"
    "wifi/wifi_provision.cc"
    "servo/servo.cc"
    "servo/servo_choreographer.cc"
)

set(INCLUDE_DIRS
    "."
    "app"
    "board"
    "control"
    "display"
    "audio"
    "network"
    "protocol"
    "wifi"
    "servo"
)

idf_component_register(
    SRCS ${SOURCES}
    INCLUDE_DIRS ${INCLUDE_DIRS}
    PRIV_REQUIRES
        nvs_flash
        esp_wifi
        esp_netif
        esp_event
        esp_driver_gpio
        esp_driver_i2c
        esp_driver_i2s
        esp_driver_ledc
        esp_lcd
        esp_app_format
        esp_http_server
        esp_websocket_client
        espressif__esp_audio_codec
        mbedtls
        spiffs
        json
    EMBED_TXTFILES
        "certs/ca.crt"
    EMBED_FILES
        "assets/tmp/wake_reply.wav"
)

set(SR_MODELS_DIR "${CMAKE_CURRENT_BINARY_DIR}/srmodels_storage")
set(SR_MODELS_STAMP "${SR_MODELS_DIR}/.stamp")
set(ESP_SR_MODEL_PATH "${PROJECT_DIR}/managed_components/espressif__esp-sr/model")

add_custom_command(
    OUTPUT ${SR_MODELS_STAMP}
    COMMAND ${CMAKE_COMMAND} -E make_directory ${SR_MODELS_DIR}
    COMMAND python ${PROJECT_DIR}/tools/build_srmodels.py
            --esp_sr_model_path ${ESP_SR_MODEL_PATH}
            --output_dir ${SR_MODELS_DIR}
    COMMAND ${CMAKE_COMMAND} -E touch ${SR_MODELS_STAMP}
    DEPENDS
        ${PROJECT_DIR}/tools/build_srmodels.py
    COMMENT "Building srmodels.bin for local wake service"
    VERBATIM
)

add_custom_target(generated_srmodels ALL DEPENDS ${SR_MODELS_STAMP})
add_dependencies(${COMPONENT_LIB} generated_srmodels)
spiffs_create_partition_image(storage ${SR_MODELS_DIR} FLASH_IN_PROJECT DEPENDS ${SR_MODELS_STAMP})
