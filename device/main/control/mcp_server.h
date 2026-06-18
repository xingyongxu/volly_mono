#pragma once

#include <functional>
#include <optional>
#include <string>
#include <vector>

#include <cJSON.h>

namespace edge_volly {

class IStatusDisplay;
class ISpeaker;
class IServoController;
class Application;

struct McpToolProperty {
    enum class Type {
        kBoolean = 0,
        kInteger,
        kString,
    };

    std::string name;
    Type type = Type::kString;
    bool required = true;
    std::optional<int> min_value;
    std::optional<int> max_value;
};

struct McpToolDefinition {
    std::string name;
    std::string description;
    std::vector<McpToolProperty> properties;
    std::function<bool(const cJSON *arguments, std::string *result, std::string *error)> handler;
};

class McpServer {
public:
    using ReplyFn = std::function<void(const std::string &payload)>;
    using ToolCallFn = std::function<bool(const std::string &tool_name,
                                          const cJSON *arguments,
                                          std::string *result,
                                          std::string *error)>;

    McpServer();

    void RegisterDefaultTools(IStatusDisplay &display,
                              ISpeaker &speaker,
                              IServoController &servo,
                              Application *application = nullptr);
    void SetToolCallHandler(ToolCallFn handler);
    void HandleMessage(const std::string &message, const ReplyFn &reply) const;
    static bool ReadRequiredInt(const cJSON *arguments, const char *name,
                                int min_value, int max_value,
                                int *out_value, std::string *error);
    static bool ReadRequiredString(const cJSON *arguments, const char *name,
                                   std::string *out_value, std::string *error);

private:
    void RegisterTool(McpToolDefinition tool);
    void ReplyResult(const std::string &id_json, const std::string &result, const ReplyFn &reply) const;
    void ReplyError(const std::string &id_json, const std::string &error, const ReplyFn &reply) const;
    std::string BuildToolsListResult() const;
    static std::string BuildTextToolResult(const std::string &text);
    static cJSON *BuildInputSchema(const McpToolDefinition &tool);

    std::vector<McpToolDefinition> tools_;
    ToolCallFn tool_call_handler_;
};

}  // namespace edge_volly
