CREATE TABLE IF NOT EXISTS conversation_messages (
    message_id INTEGER PRIMARY KEY AUTOINCREMENT,
    tenant_id TEXT NOT NULL,
    conversation_id TEXT NOT NULL,
    device_id TEXT NOT NULL,

    role TEXT NOT NULL
        CHECK (role IN ('system', 'user', 'assistant', 'tool')),
    content TEXT NOT NULL,
    turn_index INTEGER NOT NULL,
    intent_category TEXT NOT NULL DEFAULT '',

    tool_name TEXT DEFAULT NULL,
    tool_arguments_json TEXT DEFAULT NULL,
    tool_result_json TEXT DEFAULT NULL,

    created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,

    FOREIGN KEY (tenant_id, conversation_id)
        REFERENCES conversations(tenant_id, conversation_id)
        ON DELETE CASCADE,
    FOREIGN KEY (tenant_id, device_id)
        REFERENCES devices(tenant_id, device_id)
);

CREATE INDEX IF NOT EXISTS idx_conversation_messages_conversation
ON conversation_messages (tenant_id, conversation_id, message_id);

CREATE INDEX IF NOT EXISTS idx_conversation_messages_device
ON conversation_messages (tenant_id, device_id, message_id DESC);

CREATE INDEX IF NOT EXISTS idx_conversation_messages_turn
ON conversation_messages (tenant_id, device_id, turn_index DESC);
