#include "control/mcp_server.h"

#include <algorithm>

#include "app/application.h"
#include "app/device_services.h"
#include "audio/wav_asset_registry.h"
#include "esp_app_desc.h"
#include "esp_log.h"
#include "servo/servo_choreographer.h"

namespace edge_volly {

static const char *TAG = "mcp_server";
static constexpr const char *kProtocolVersion = "2024-11-05";

McpServer::McpServer() = default;

void McpServer::SetToolCallHandler(ToolCallFn handler) {
    tool_call_handler_ = std::move(handler);
}

void McpServer::RegisterDefaultTools(IStatusDisplay &display,
                                     ISpeaker &speaker,
                                     IServoController &servo,
                                     Application *application) {
    McpToolDefinition servo_tool;
    servo_tool.name = "servo.set_angle";
    servo_tool.description = "Set a servo to a specific angle in degrees.";
    servo_tool.properties.push_back(McpToolProperty{
        "servo", McpToolProperty::Type::kInteger, true, 1, 2});
    servo_tool.properties.push_back(McpToolProperty{
        "angle", McpToolProperty::Type::kInteger, true, 0, 180});
    servo_tool.handler = [&servo](const cJSON *arguments, std::string *result, std::string *error) {
        int servo_id = 0;
        int angle = 0;
        if (!ReadRequiredInt(arguments, "servo", 1, 2, &servo_id, error) ||
            !ReadRequiredInt(arguments, "angle", 0, 180, &angle, error)) {
            return false;
        }
        esp_err_t err = servo.SetAngle(servo_id - 1, static_cast<float>(angle));
        if (err != ESP_OK) {
            *error = "failed to drive servo";
            return false;
        }
        *result = BuildTextToolResult("servo " + std::to_string(servo_id) + " set to " + std::to_string(angle));
        return true;
    };
    RegisterTool(std::move(servo_tool));

    // servo.register_motion — 注册命名关键帧编排
    McpToolDefinition register_motion_tool;
    register_motion_tool.name = "servo.register_motion";
    register_motion_tool.description =
        "Register a named servo motion sequence (max 20 motions, 50 keyframes each). "
        "Same name overwrites. Each keyframe has delay_ms and array of servo targets.";
    register_motion_tool.properties.push_back(McpToolProperty{
        "name", McpToolProperty::Type::kString, true, std::nullopt, std::nullopt});
    // keyframes 作为 JSON array，schema 层面用 string 类型（实际解析 JSON）
    register_motion_tool.properties.push_back(McpToolProperty{
        "keyframes", McpToolProperty::Type::kString, true, std::nullopt, std::nullopt});
    register_motion_tool.handler = [&servo](const cJSON *arguments, std::string *result, std::string *error) {
        // 解析 name
        const cJSON *name_item = cJSON_GetObjectItem(arguments, "name");
        if (!cJSON_IsString(name_item) || strlen(name_item->valuestring) == 0) {
            *error = "missing or empty 'name'";
            return false;
        }
        // 解析 keyframes array
        const cJSON *kf_array = cJSON_GetObjectItem(arguments, "keyframes");
        if (!cJSON_IsArray(kf_array)) {
            *error = "'keyframes' must be an array";
            return false;
        }
        MotionSequence motion;
        motion.name = name_item->valuestring;
        int kf_count = cJSON_GetArraySize(kf_array);
        for (int i = 0; i < kf_count; ++i) {
            const cJSON *kf_item = cJSON_GetArrayItem(kf_array, i);
            Keyframe kf;
            const cJSON *delay = cJSON_GetObjectItem(kf_item, "delay_ms");
            kf.delay_ms = cJSON_IsNumber(delay) ? (uint32_t)delay->valueint : 0;
            const cJSON *targets = cJSON_GetObjectItem(kf_item, "targets");
            if (cJSON_IsArray(targets)) {
                int t_count = cJSON_GetArraySize(targets);
                for (int j = 0; j < t_count; ++j) {
                    const cJSON *t = cJSON_GetArrayItem(targets, j);
                    ServoTarget target;
                    const cJSON *sid = cJSON_GetObjectItem(t, "servo");
                    const cJSON *ang = cJSON_GetObjectItem(t, "angle");
                    if (!cJSON_IsNumber(sid) || !cJSON_IsNumber(ang)) continue;
                    target.servo_id = sid->valueint - 1;  // 1-based → 0-based
                    target.angle_deg = (float)ang->valuedouble;
                    kf.targets.push_back(target);
                }
            }
            motion.keyframes.push_back(std::move(kf));
        }
        esp_err_t err = servo.RegisterMotion(motion);
        if (err != ESP_OK) {
            *error = "failed to register motion: " + std::string(esp_err_to_name(err));
            return false;
        }
        *result = BuildTextToolResult("motion '" + motion.name + "' registered with " +
                                      std::to_string(motion.keyframes.size()) + " keyframes");
        return true;
    };
    RegisterTool(std::move(register_motion_tool));

    // servo.play_motion — 触发执行已注册的命名动作
    McpToolDefinition play_motion_tool;
    play_motion_tool.name = "servo.play_motion";
    play_motion_tool.description =
        "Play a previously registered servo motion by name. Non-blocking.";
    play_motion_tool.properties.push_back(McpToolProperty{
        "name", McpToolProperty::Type::kString, true, std::nullopt, std::nullopt});
    play_motion_tool.handler = [&servo](const cJSON *arguments, std::string *result, std::string *error) {
        std::string name;
        if (!ReadRequiredString(arguments, "name", &name, error)) {
            return false;
        }
        esp_err_t err = servo.PlayMotion(name);
        if (err == ESP_ERR_NOT_FOUND) {
            auto list = servo.ListMotions();
            std::string available;
            for (const auto &m : list) {
                if (!available.empty()) available += ", ";
                available += m;
            }
            *error = "motion '" + name + "' not found. available: [" + available + "]";
            return false;
        }
        if (err != ESP_OK) {
            *error = "failed to play motion: " + std::string(esp_err_to_name(err));
            return false;
        }
        *result = BuildTextToolResult("playing motion '" + name + "'");
        return true;
    };
    RegisterTool(std::move(play_motion_tool));

    McpToolDefinition beep_tool;
    beep_tool.name = "speaker.play_beep";
    beep_tool.description = "Play a short local notification beep.";
    beep_tool.handler = [&speaker](const cJSON *arguments, std::string *result, std::string *error) {
        (void)arguments;
        esp_err_t err = speaker.PlayBeep();
        if (err != ESP_OK) {
            *error = "failed to play beep";
            return false;
        }
        *result = BuildTextToolResult("beep played");
        return true;
    };
    RegisterTool(std::move(beep_tool));

    McpToolDefinition wav_asset_tool;
    wav_asset_tool.name = "speaker.play_wav_asset";
    wav_asset_tool.description = "Play a bundled local WAV asset by name.";
    wav_asset_tool.properties.push_back(McpToolProperty{
        "name", McpToolProperty::Type::kString, true, std::nullopt, std::nullopt});
    wav_asset_tool.handler = [&speaker](const cJSON *arguments, std::string *result, std::string *error) {
        std::string name;
        if (!ReadRequiredString(arguments, "name", &name, error)) {
            return false;
        }
        const uint8_t *data = nullptr;
        size_t size = 0;
        if (!FindEmbeddedWavAsset(name, &data, &size) || data == nullptr || size == 0) {
            *error = "unknown wav asset, available: " + ListEmbeddedWavAssetNames();
            return false;
        }
        esp_err_t err = speaker.PlayWav(data, size);
        if (err != ESP_OK) {
            *error = "failed to play wav asset";
            return false;
        }
        *result = BuildTextToolResult("wav asset played: " + name);
        return true;
    };
    RegisterTool(std::move(wav_asset_tool));

    McpToolDefinition display_tool;
    display_tool.name = "display.show_status";
    display_tool.description = "Show a short status text on the device display.";
    display_tool.properties.push_back(McpToolProperty{
        "text", McpToolProperty::Type::kString, true, std::nullopt, std::nullopt});
    display_tool.handler = [&display](const cJSON *arguments, std::string *result, std::string *error) {
        std::string text;
        if (!ReadRequiredString(arguments, "text", &text, error)) {
            return false;
        }
        esp_err_t err = display.ShowStatus(text);
        if (err != ESP_OK) {
            *error = "failed to update display";
            return false;
        }
        *result = BuildTextToolResult("display updated");
        return true;
    };
    RegisterTool(std::move(display_tool));

    if (application != nullptr) {
        McpToolDefinition wake_start_tool;
        wake_start_tool.name = "voice.wake_start";
        wake_start_tool.description = "Trigger a local wake event and start listening.";
        wake_start_tool.properties.push_back(McpToolProperty{
            "text", McpToolProperty::Type::kString, false, std::nullopt, std::nullopt});
        wake_start_tool.handler = [application](const cJSON *arguments, std::string *result, std::string *error) {
            std::string text;
            if (cJSON_IsObject(arguments)) {
                const cJSON *value = cJSON_GetObjectItem(arguments, "text");
                if (cJSON_IsString(value)) {
                    text = value->valuestring;
                }
            }
            application->TriggerWakeForTest(text);
            *result = BuildTextToolResult("wake start triggered");
            (void)error;
            return true;
        };
        RegisterTool(std::move(wake_start_tool));

        McpToolDefinition wake_stop_tool;
        wake_stop_tool.name = "voice.stop";
        wake_stop_tool.description = "Stop the current local listening session.";
        wake_stop_tool.properties.push_back(McpToolProperty{
            "reason", McpToolProperty::Type::kString, false, std::nullopt, std::nullopt});
        wake_stop_tool.handler = [application](const cJSON *arguments, std::string *result, std::string *error) {
            std::string reason = "tool stop";
            if (cJSON_IsObject(arguments)) {
                const cJSON *value = cJSON_GetObjectItem(arguments, "reason");
                if (cJSON_IsString(value)) {
                    reason = value->valuestring;
                }
            }
            application->TriggerStopForTest(reason);
            *result = BuildTextToolResult("voice stop triggered");
            (void)error;
            return true;
        };
        RegisterTool(std::move(wake_stop_tool));
    }
}

void McpServer::HandleMessage(const std::string &message, const ReplyFn &reply) const {
    cJSON *root = cJSON_Parse(message.c_str());
    if (root == nullptr) {
        ESP_LOGE(TAG, "invalid JSON-RPC payload");
        return;
    }

    const cJSON *version = cJSON_GetObjectItem(root, "jsonrpc");
    const cJSON *method = cJSON_GetObjectItem(root, "method");
    const cJSON *id = cJSON_GetObjectItem(root, "id");
    const cJSON *params = cJSON_GetObjectItem(root, "params");

    if (!cJSON_IsString(version) || std::string(version->valuestring) != "2.0" ||
        !cJSON_IsString(method) || (!cJSON_IsNumber(id) && !cJSON_IsString(id))) {
        ESP_LOGW(TAG, "invalid JSON-RPC envelope, ignoring");
        cJSON_Delete(root);
        return;
    }

    const std::string method_name = method->valuestring;
    // Preserve original id as raw JSON: number → "123", string → "\"abc\""
    std::string id_json;
    if (cJSON_IsNumber(id)) {
        id_json = std::to_string(id->valueint);
    } else {
        id_json = std::string("\"") + id->valuestring + "\"";
    }

    if (method_name == "initialize") {
        const esp_app_desc_t *app_desc = esp_app_get_description();
        std::string result = "{\"protocolVersion\":\"" + std::string(kProtocolVersion) +
                             "\",\"capabilities\":{\"tools\":{}},\"serverInfo\":{\"name\":\"edge_volly\",\"version\":\"" +
                             std::string(app_desc->version) + "\"}}";
        ReplyResult(id_json, result, reply);
    } else if (method_name == "tools/list") {
        ESP_LOGI(TAG, "tools/list request received, id=%s, returning %u tools:",
                 id_json.c_str(), static_cast<unsigned>(tools_.size()));
        for (size_t i = 0; i < tools_.size(); ++i) {
            ESP_LOGI(TAG, "  tool[%u]: %s - %s",
                     static_cast<unsigned>(i),
                     tools_[i].name.c_str(),
                     tools_[i].description.c_str());
        }
        ReplyResult(id_json, BuildToolsListResult(), reply);
    } else if (method_name == "tools/call") {
        if (!cJSON_IsObject(params)) {
            ReplyError(id_json, "missing params", reply);
            cJSON_Delete(root);
            return;
        }
        const cJSON *name = cJSON_GetObjectItem(params, "name");
        const cJSON *arguments = cJSON_GetObjectItem(params, "arguments");
        if (!cJSON_IsString(name)) {
            ReplyError(id_json, "missing tool name", reply);
            cJSON_Delete(root);
            return;
        }

        ESP_LOGI(TAG, "tools/call requested: \"%s\"", name->valuestring);
        auto tool_it = std::find_if(tools_.begin(), tools_.end(), [&name](const McpToolDefinition &tool) {
            return tool.name == name->valuestring;
        });
        if (tool_it == tools_.end()) {
            ESP_LOGW(TAG, "unknown tool \"%s\", registered tools:", name->valuestring);
            for (const auto &t : tools_) {
                ESP_LOGW(TAG, "  - \"%s\"", t.name.c_str());
            }
            ReplyError(id_json, "unknown tool", reply);
            cJSON_Delete(root);
            return;
        }

        std::string result;
        std::string error;
        bool ok = false;
        if (tool_call_handler_) {
            ok = tool_call_handler_(tool_it->name, arguments, &result, &error);
        } else {
            ok = tool_it->handler(arguments, &result, &error);
        }
        if (!ok) {
            ReplyError(id_json, error.empty() ? "tool failed" : error, reply);
            cJSON_Delete(root);
            return;
        }
        ReplyResult(id_json, result, reply);
    } else {
        ReplyError(id_json, "method not implemented", reply);
    }

    cJSON_Delete(root);
}

void McpServer::RegisterTool(McpToolDefinition tool) {
    tools_.push_back(std::move(tool));
}

void McpServer::ReplyResult(const std::string &id_json, const std::string &result, const ReplyFn &reply) const {
    reply("{\"jsonrpc\":\"2.0\",\"id\":" + id_json + ",\"result\":" + result + "}");
}

void McpServer::ReplyError(const std::string &id_json, const std::string &error, const ReplyFn &reply) const {
    reply("{\"jsonrpc\":\"2.0\",\"id\":" + id_json + ",\"error\":{\"message\":\"" + error + "\"}}");
}

std::string McpServer::BuildToolsListResult() const {
    cJSON *result = cJSON_CreateObject();
    cJSON *tools = cJSON_CreateArray();
    for (const auto &tool : tools_) {
        cJSON *item = cJSON_CreateObject();
        cJSON_AddStringToObject(item, "name", tool.name.c_str());
        cJSON_AddStringToObject(item, "description", tool.description.c_str());
        cJSON *schema = BuildInputSchema(tool);
        cJSON_AddItemToObject(item, "inputSchema", schema);
        cJSON_AddItemToArray(tools, item);
    }
    cJSON_AddItemToObject(result, "tools", tools);

    char *json = cJSON_PrintUnformatted(result);
    std::string output = json ? json : "{}";
    cJSON_free(json);
    cJSON_Delete(result);
    return output;
}

std::string McpServer::BuildTextToolResult(const std::string &text) {
    cJSON *result = cJSON_CreateObject();
    cJSON *content = cJSON_CreateArray();
    cJSON *item = cJSON_CreateObject();
    cJSON_AddStringToObject(item, "type", "text");
    cJSON_AddStringToObject(item, "text", text.c_str());
    cJSON_AddItemToArray(content, item);
    cJSON_AddItemToObject(result, "content", content);
    cJSON_AddBoolToObject(result, "isError", false);

    char *json = cJSON_PrintUnformatted(result);
    std::string output = json ? json : "{}";
    cJSON_free(json);
    cJSON_Delete(result);
    return output;
}

cJSON *McpServer::BuildInputSchema(const McpToolDefinition &tool) {
    cJSON *schema = cJSON_CreateObject();
    cJSON *properties = cJSON_CreateObject();
    cJSON *required = cJSON_CreateArray();

    cJSON_AddStringToObject(schema, "type", "object");
    for (const auto &property : tool.properties) {
        cJSON *entry = cJSON_CreateObject();
        switch (property.type) {
            case McpToolProperty::Type::kBoolean:
                cJSON_AddStringToObject(entry, "type", "boolean");
                break;
            case McpToolProperty::Type::kInteger:
                cJSON_AddStringToObject(entry, "type", "integer");
                if (property.min_value.has_value()) {
                    cJSON_AddNumberToObject(entry, "minimum", property.min_value.value());
                }
                if (property.max_value.has_value()) {
                    cJSON_AddNumberToObject(entry, "maximum", property.max_value.value());
                }
                break;
            case McpToolProperty::Type::kString:
            default:
                cJSON_AddStringToObject(entry, "type", "string");
                break;
        }
        cJSON_AddItemToObject(properties, property.name.c_str(), entry);
        if (property.required) {
            cJSON_AddItemToArray(required, cJSON_CreateString(property.name.c_str()));
        }
    }

    cJSON_AddItemToObject(schema, "properties", properties);
    cJSON_AddItemToObject(schema, "required", required);
    return schema;
}

bool McpServer::ReadRequiredInt(const cJSON *arguments, const char *name,
                                int min_value, int max_value,
                                int *out_value, std::string *error) {
    if (!cJSON_IsObject(arguments)) {
        *error = std::string("missing arguments for ") + name;
        return false;
    }
    const cJSON *value = cJSON_GetObjectItem(arguments, name);
    if (!cJSON_IsNumber(value)) {
        *error = std::string("missing integer argument ") + name;
        return false;
    }
    if (value->valueint < min_value || value->valueint > max_value) {
        *error = std::string(name) + " out of range";
        return false;
    }
    *out_value = value->valueint;
    return true;
}

bool McpServer::ReadRequiredString(const cJSON *arguments, const char *name,
                                   std::string *out_value, std::string *error) {
    if (!cJSON_IsObject(arguments)) {
        *error = std::string("missing arguments for ") + name;
        return false;
    }
    const cJSON *value = cJSON_GetObjectItem(arguments, name);
    if (!cJSON_IsString(value)) {
        *error = std::string("missing string argument ") + name;
        return false;
    }
    *out_value = value->valuestring;
    return true;
}

}  // namespace edge_volly
