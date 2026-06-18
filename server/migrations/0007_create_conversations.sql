CREATE TABLE IF NOT EXISTS conversations (
    conversation_id TEXT PRIMARY KEY,
    tenant_id TEXT NOT NULL,
    device_id TEXT NOT NULL,

    session_id TEXT DEFAULT NULL,
    source TEXT NOT NULL DEFAULT 'device'
        CHECK (source IN ('device', 'app', 'system')),
    status TEXT NOT NULL DEFAULT 'active'
        CHECK (status IN ('active', 'closed', 'aborted')),

    started_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
    ended_at TIMESTAMP DEFAULT NULL,

    FOREIGN KEY (tenant_id, device_id)
        REFERENCES devices(tenant_id, device_id),

    UNIQUE (tenant_id, conversation_id)
);

CREATE INDEX IF NOT EXISTS idx_conversations_device
ON conversations (tenant_id, device_id, started_at DESC);

CREATE INDEX IF NOT EXISTS idx_conversations_status
ON conversations (tenant_id, status);
