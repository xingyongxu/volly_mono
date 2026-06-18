CREATE TABLE IF NOT EXISTS device_llm_routes (
    tenant_id TEXT NOT NULL,
    device_id TEXT NOT NULL,
    intent_name TEXT NOT NULL,

    provider TEXT NOT NULL,
    model TEXT NOT NULL DEFAULT '',
    temperature REAL NOT NULL DEFAULT 0.7,
    max_tokens INTEGER NOT NULL DEFAULT 512,

    created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,

    PRIMARY KEY (tenant_id, device_id, intent_name),
    FOREIGN KEY (tenant_id, device_id)
        REFERENCES devices(tenant_id, device_id)
        ON DELETE CASCADE
);

CREATE INDEX IF NOT EXISTS idx_device_llm_routes_device
ON device_llm_routes (tenant_id, device_id);
